# Products tree and search on Speasy's inventory store

Issue: #154. Speasy side: speasy#433, PR speasy#466. Store: speasy-inventory-store 0.4.0 (to be released).
Background, prototype and measurements: `QT_INTEGRATION.md` in the store's repository.

## Goal

SciQLopPlots' `ProductsModel` reads Speasy's inventory in place. SciQLop stops copying it node by node.
Today the copy costs about 2.1 GB and several seconds of GUI time; the store holds the same content in about 75 MB.

## What must not change

- Product paths: templates, workspaces, drag and drop and notebooks hold them.
- `ProductsModel.node(path)`, `add_node`, `remove_node` and `ProductsModelNode`: plugins use them.
- What the tree shows.

## What the tree shows today, against the store

Checked on a saved full inventory (77,256 products, 8,025 folders):

| rule in `_explore_steps` | store |
|---|---|
| label and path element: metadata `name` unless "AMDA", else the key | the same rule: `INV_TEXT_DISPLAY` |
| catalogs and time tables hidden (222 nodes) | to filter, by kind |
| children of a product hidden (components, template arguments) | to filter: a product has no children |
| folders with no product below hidden (141) | to filter |
| `cdpp3dview/Transforms/` hidden | to filter, by uid prefix |
| no two siblings with one name | so a path names one node; the first wins, as today |

Computed metadata, absent from the store:

| value | used by | comes from |
|---|---|---|
| `speasy_id`, `stable_id`, `uid`, `provider` | plotting, search, templates | provider and uid of the node: C++ |
| `components` | labels, when a product is plotted | the node and its component children, the rules of `get_components`: C++ |
| parameter type | graph type, comparison picker, `type:` in the search | the rules of `data_serie_type`, moved to C++ |
| `instrument_description` | search text | the store's index already covers the descriptions of the folders above |

## Design

### SciQLopPlots

`ProductsModel.mount_inventory(path, inventory, folders)`: `inventory` is the Python object giving the capsule
`__inventory_db_c_api__`; the header `inventory_db.h` is vendored. No link to the store, no import. `folders` gives the
icon and description of some folders, by path. The rules of the tables above are C++ code, in one file
(`InventoryRules.cpp`): as options they would have been a small language of their own. They read the nodes themselves,
never their depth nor what the inventory is made of:

- An archive is a folder whose uid is its provider's name. It goes by its key; its products' `instrument_description`
  stops there.
- A product's `provider()` is the inventory's: `cda`, `amda`... `provider:cda` works in the search.
- A product without uid belongs to no archive. Nothing is computed for it: its metadata tells everything, with
  `_parameter_type` and `_display_name` for what metadata has no word for.
- A path names one node: a folder known to both the inventory and `add_node` holds the products of both.

- **`InventoryConnection`**: connection, pinned version, change log. The only code calling the C interface.
- **Store-backed nodes**: `ProductsModelNode` whose children are created when Qt or `node(path)` asks for them, and
  whose metadata, tooltip and text are read when needed. Created on the model's thread only.
- **Changes** (provider started, lazy node loaded, refresh) become insert and remove rows for the nodes that exist.
  The children of each changed folder are compared by id with the latest version: no replay of the change log.
- **Search**: the store searches in the background, one task at a time, up to a second on 4 cores. Results are
  inventory ids: the list creates no node, the tree only those of the folders it opens. Nodes added the old way are
  scored as today and merged. The tree filter no longer uses Qt's recursive filtering, which walks every row.
- `inventory_changed()` tells about changes where no node exists: `rowsInserted` can't. `searching()` tells that
  results are still to come: code pumping events until the row count settles must wait on it instead.
- `remove_node` on an inventory's node emits `removal_requested(path)`: the inventory's owner takes it out. Dropped by
  the model alone, the row would come back with the next change.
- **Lazy nodes** say they have children. Opening one emits `load_requested(path, product_id)`; SciQLop loads it in a
  thread and answers `load_finished(path, error)`. The row says "(loading…)"; on an error it closes, its tooltip says
  why, and opening it again retries. A lazy node is a HAPI server or dataset (its **kind**) whose `hapi_loaded` is false:
  the proxy's servers are plain folders which keep that flag though they are full.
- Code naming a product (template, notebook, `%plot`, agent tool) asks `unloaded_id(path)` what is left to load on the
  way, level by level (`SciQLop/core/products_on_demand.py`). A server that failed less than a minute ago isn't asked
  again there, so that the GUI thread never waits for it. The search only finds what is loaded.

### SciQLop

- `sciqlop_app.py` sets `SPEASY_INVENTORIES_BACKEND=native` before Speasy is imported. Not the launcher: an older
  installed launcher can start a newer SciQLop.
- One inventory holds everything (`core/products_inventory.py`), mounted once, at the root of the tree. Speasy's is
  attached inside it, as `speasy` (store 0.4: `attach` takes an inventory). Virtual products, scenes and models are
  added to it by `add_product_node`. So one search ranks them all, and SciQLopPlots sees an ordinary inventory.
- The Speasy plugin attaches Speasy's inventory instead of running `explore_nodes`; it answers `load_requested` in a
  worker. `provider_of(node)` maps an archive's product to the Speasy data provider.
- Products that a plugin adds with `ProductsModel.add_node` stay ordinary nodes. To rank them with the rest, smart
  search puts their texts in an inventory next to the first one, used for scores only.
- Smart search takes BM25 from the store. Embeddings stay, and need every product's text: a worker reads it
  (`ProductsModel.inventory_texts`), and the subprocess only embeds what changed.
- `_patch_speasy_inventory_registration`, `ThreadStorage` and `explore_nodes` are deleted.

## Steps

Steps 1 and 2 are released together: the old search walks every product at each change, which creates every node.

1. SciQLopPlots: connection, store-backed nodes, filters of the table above, changes. Same tree as today, tested node
   by node against `explore_nodes`, under `QAbstractItemModelTester`.
2. SciQLopPlots: search and completion through the store.
3. SciQLop: mount, native backend, computed values. Memory and startup measured before and after.
4. SciQLop: own products in an inventory, smart search on the store.
5. HAPI in the tree, loading on demand. Done before the first release.

Releases in order: store 0.4.0, Speasy (after #466), SciQLopPlots, then SciQLop raises the minimum versions.

## Risks

- `ProductsModel.node(path)` creates nodes now, so a call from another thread is no longer a plain read. List the
  callers before step 3 (done in C++: another thread gets the nodes that exist, and creates none); such a call must hop to the model's thread or be refused, never create.
- A refresh gives an archive new ids. Its nodes follow by name, so plots keep their product and folders stay open; a
  Python wrapper only dies with a product that is gone, as with `remove_node`.
- `node(path)` applies the pending changes first: what was just published is found, as after `add_node`.
- `Qt` asks for all children of a folder with 10,000 datasets when it opens: nodes are created for one level only.
- Old Speasy without the native backend: not supported by the new SciQLop, no second code path.
