# Changelog

## Unreleased

### Catalogs: Shared Catalogs (cocat-rs) replaces the tscat catalogues

- Catalogs (cocat-rs): when you are signed out, the first line of the catalogue pane says so. Double-click it to sign in.
- Catalogs (cocat-rs): the default CoCat server is now `https://sciqlop.lpp.polytechnique.fr/cocat/`, which runs cocat-rs. A saved `/cocat-dev/` address keeps working: it stays as another name for the same server.
- **The old catalogue plugins are removed**: "Tscat Catalogs" ("My Catalogs") and the old Python "Collaborative Catalogs" ("Shared"). If you need the tscat catalogues plugin itself, keep an older SciQLop. Their entries disappear from Settings › Plugins, and `tscat_gui` is no longer a dependency.
- The cocat-rs catalogue plugin, "Catalogs (cocat-rs)" in the catalog tree, ships with SciQLop and is on by default. If you had installed it from the Plugin Store, SciQLop now loads its own copy, and the separately installed package is ignored (it can be removed from the workspace).
- **Your tscat catalogues are imported at the first start**: events, attributes, ratings, tags, the trash, and dynamic catalogues as smart catalogues. Signed in, they go into your account's own project, which is private and cannot be shared. Signed out, they go into "My catalogues", kept on this computer, and SciQLop offers to move them into your account when you sign in. What cannot be kept as it was (an event dated before 1677 or after 2262, a filter CoCat cannot express) is listed in a message and in the log. If another program holds the tscat database (an older SciQLop still running), SciQLop says so once and tries again quietly at each start. "Import tscat catalogues" in a project's menu does the same on request, and never makes duplicates.
- Catalogs (cocat-rs): bringing catalogues into your account (the move at sign-in, "Move into …", the tscat import at the first start and from the menu) never loses what your account already holds. What only one side has comes in or stays. When a catalogue is on both sides in different versions (the same tscat catalogues imported on two computers, then changed), or two catalogues share one name in one folder, one window lists them with a summary of each side (events, events only on that side, events that differ, last change) and you choose for each: keep your account's, keep this computer's, or keep both (this computer's under a name you type, "… (from this computer)" to start with; a name already in that folder is refused). By default your account's version stays, and two catalogues of one name are both kept. Cancel brings nothing in and asks again later. Before, one of the two versions was dropped at random. "All events" no longer disappears after an import or a move, and a catalogue made and trashed before another computer syncs no longer shows there. The move question names the local catalogues as the tree shows them ("On this computer").
- **Going back to an older SciQLop**: the tscat database is only read, never changed. An older SciQLop finds your tscat catalogues as they were at the upgrade. Catalogues made or edited in SciQLop since then are not in tscat, and do not go back into it.
- A smart catalogue whose rule cannot be used says so: its tooltip reads "Invalid rule" with the reason, instead of asking to update cocat-rs, and the status bar tells it once.
- A smart catalogue has a funnel in its colour in the catalog tree, instead of the dot of a catalogue you fill by hand. Its colour still matches its events on the plots.
- Catalogs: each open project shows "All events", every event of the project outside the trash, read when you open it and kept up to date. It is a view: nothing to rename, delete or edit.
- Catalogs: the event table shows a catalogue's columns in its file's own order, when the catalogue keeps one (AMDA catalogues shared through the relay do): "Col 2" comes before "Col 10" again. Other columns follow, sorted, as before.
- Catalogs: the event table's filter no longer slows typing on big catalogues (it matches in the background), says how many events it keeps ("1,203 of 116,370"), and is remembered for each catalogue until SciQLop closes. "Show only these on the plots" (off by default) makes the panels draw only the events the filter keeps.
- Notebooks and agents: `catalogs.filter(path, text)` gives the events of any catalogue that the browser's filter box would keep.
- Catalogs (cocat-rs): a project or a public catalogue opens in the background. The window no longer stops while a big one is read from its copy on this computer; meanwhile its icon, tooltip and menu say "Opening…". SciQLop needs cocat-rs 0.13.33, which also gives the memory of a closed project back: before, each sign-out, reconnection or "Unfollow" kept it until SciQLop was closed, hundreds of MB for a big catalogue.
- Catalogs (cocat-rs): signing in no longer freezes SciQLop for seconds. Opening a project read every catalogue's events on the spot, 4 s for one of 87,000 events; now a catalogue is read in the background when first used (opened, plotted, searched), as smart catalogues already were.
- Catalogs: a catalogue of 100,000 events opens in about 0.2 s instead of 8 s, and each change of its filter shows in about 25 ms instead of 2 to 11 s. The event table now sorts and filters its events itself, once per change, instead of row by row.
- Catalogs (cocat-rs): the box above a catalogue's events is the CoCat web app's search box. It takes plain words or a search (`tag:shock confidence:>=0.7`), filters as you type without freezing on big projects, colours the parts of a search, completes fields, tags, authors and catalogue names, says what is wrong in plain words with the wrong part underlined (the table keeps the last good filter meanwhile), and offers the web app's presets. "Save as smart catalogue…" makes a smart catalogue of the search, looking in the shown catalogue or in all events of the project, and opens it. `catalogs.filter` takes the same language on these catalogues. Needs cocat-rs 0.12.
- Catalogs (cocat-rs): "Search in" under the box, as in the web app. "This catalogue" filters what it holds; nothing is saved. "All events" searches the whole project and "Public catalogues" the public catalogues on the server: the table shows what the catalogue would hold with that search as its own, with how many events would match, and the public catalogue each event comes from. "Save" keeps it, "Revert" gives the saved search back. A catalogue with a search opens on where it looks. A project's "All events" has a "Public catalogues" switch instead, which only shows what they hold. A search with no text form (merge, shift, window…) says so and offers "Edit as JSON…". A text that does not read yet (half typed) leaves the table as it was before it, instead of showing "0 of N".
- Catalogs (cocat-rs): a catalogue's right-click menu has "Save version…", where its History is: it saves the whole project as a version named after the catalogue, and the catalogue's History lists it when it changed the catalogue. On a project, the entry now reads "Save version of the whole project…".
- Catalogs (cocat-rs): "New catalogue…" and "New folder…" show again in My catalogues and in the projects you can edit (rows in the tree, and the New menu), not only in a folder made later. The tree placed each project from the project list, before it was joined and writable, and was never told it now was.
- Catalogs (cocat-rs): Tab completes in the search box. With the list open, it takes the highlighted suggestion, or the first; with the list closed, it takes the only suggestion for the word at the cursor, or opens the list when several fit. With nothing to complete, Tab moves on as before; Shift+Tab always moves back.
- Catalogs (cocat-rs): in "Public catalogues", the search box completes and checks `catalogue:` with the server's public catalogue names, not the project's: a suggestion it offers is never refused afterwards ("No catalogue is named …"). While the line has a mistake, or the public catalogues cannot be asked, there is no count and no Save. When the server sends only the first public events of more, the count says so. Needs cocat-rs 0.12.8.
- Catalogs (cocat-rs): the search box completes the right word, and underlines the right part, after an emoji; a mistake at the end of the line (`tag:`) is underlined too.
- Catalogs (cocat-rs): event discussions, as in the web app. An event with messages shows a bubble with their count at the start of its row in the event table. Right-click an event (in the table or on a plot) › Discussion… opens its messages: write one, mention a member of the project with Mention (or @ and their email), delete your own. When someone mentions you, SciQLop tells you. Counts are checked every 45 s while signed in and online. A project kept on this computer, or a followed public catalogue, has no discussions. Providers can show their own badge on event rows (`CatalogProvider.event_badge`).
- Catalogs (cocat-rs): a panel's right-click › Catalogs › "Public catalogues here…" lists the public catalogues with events in the panel's time range, most events first, with how many are in the range. Tick one to show its events on the panel; it loads if needed. This is the web app's "catalogues with events on a date", from the server's search of every public catalogue. When the range holds more than the 10,000 events the server sends, the window says some catalogues may be missing. Shown while signed in and online. Plugins can add their own entries to this Catalogs submenu (menu location `panel.catalogs`).
- Catalogs (cocat-rs): a public catalogue's tooltip says when its events run, and its phenomenon, observer and tags, before it is loaded. The CoCat server sends these from cocat-rs 0.13.22; with an older server the tooltip is as before.
- Catalogs (cocat-rs): SciQLop needs cocat-rs 0.13.27. The search box offers `note:`: `note:shock` finds the events whose note contains "shock", `_exists_:note` those that have a note. A smart catalogue made on the web with `note:` is no longer shown as having an invalid rule. In the Jupyter console and notebooks, projects, catalogues and events print as one readable line, and as a card in a notebook. A CSV with no stop column, or an empty stop, imports as instant events.
- Catalogs (cocat-rs): SciQLop needs cocat-rs 0.13.6. When the CoCat server is out of reach in a way other than refusing the connection (it says nothing, the connection drops, a proxy answers 502, 503 or 504), SciQLop now starts with your last session's catalogues and tries again, instead of showing no catalogue and not being able to quit. An edit made while a project is syncing with the server is no longer lost to an error.
- Catalogs (cocat-rs): SciQLop needs cocat-rs 0.12.11. On Windows, a new install no longer fails right after sign-in with "Cannot open project …: Access denied (os error 5)". In a search of the public catalogues, the search box completes attribute values (`region_name:Ma` offers Magnetosheath, Magnetopause…), also after a closing quote. It no longer loses a saved search on the public catalogues when it is read back (0.12.7), no longer crashes now and then when an event is added just after joining a project, and underlines a misspelt field (`auhtor:alice`) in a search of the public catalogues.
- Catalogs (cocat-rs): the search box's completion list shows each suggestion's kind (field, attribute, tag, catalogue, author, value or keyword) in small grey at the right of its row. The suggestions come ranked: names you began typing first, then by kind. AND is offered where OR is. Needs cocat-rs 0.12.5.
- Catalogs (cocat-rs): a catalogue's saved search reads back as you typed it, whichever "Search in" it uses: a search on the public catalogues such as `start:>2018` no longer comes back with no text form, editable only as JSON. SciQLop needs cocat-rs 0.12.4 for this. With cocat-rs 0.12.3, a smart catalogue or "All events" emptied itself after any edit; fixed. A misspelt field (`auhtor:me`) is underlined again, with its "did you mean".
- Catalogs: one "New" submenu in the catalogue tree's right-click menus, listing only what can be made there, always in the same order: Catalogue, Smart catalogue…, Folder (in My catalogues, a project, a folder), and Project… (on the sections). Read-only projects and public catalogues have none. "Smart catalogue…" makes an empty catalogue there, selects it and opens its search box on "All events": what you type shows in the table, and Save makes it the catalogue's search (the presets are behind the box's Presets button). A smart catalogue's menu has "Edit search…". The "New catalogue…" and "New folder…" rows in the tree stay as the one-click path. Each catalogue provider declares what it can make.
- Catalogs: if a catalogue's own filter box fails to open (a broken or outdated plugin), the browser shows the plain text filter instead and writes the error to the logs. Before, the filter bar was left empty. The cocat-rs plugin also asks for cocat-rs 0.12 now, like SciQLop: it used to ask for 0.11 and downgraded it at startup.
- Workspaces: the plugins shipped with SciQLop get their packages from SciQLop itself (`sciqlop[all]` now includes cocat-rs and tscat). The launcher no longer copies their version pins into the workspace: an older launcher used to write its own, older pins (cocat-rs 0.11) and downgrade what the workspace's SciQLop needed.
- Notebooks and agents: `catalogs.create_smart(path, search, source=None)`, `search_of`, `set_search`, `rule_of`, `set_rule`, `remove_search` and `freeze`. A wrong search raises a `cocat_rs.QueryError` that says where and suggests the field meant.
- In the catalog tree, a smart catalogue offers "Edit as JSON…" (its rule as JSON, checked as you type by previewing what it would hold, for searches one line cannot say: merge, shift, window…), "Freeze…" (a normal catalogue holding the events it picks now) and "Remove the search…" (it keeps the events it lists and stops adding events).
- Smart catalogues are read when you first open them, in the background, never when their project opens. Opening a project with a 116 000-event smart catalogue no longer freezes SciQLop (1.9 s before), and an edit in it freezes it for about 50 ms instead of over a second: a re-read now changes only the events that changed.
- Events that no catalogue lists in tscat are shown, after the import, by a smart catalogue "Not in any catalogue" in the project they went to. Importing again does not make a second one, even renamed, and none is made when every event is in a catalogue.
- Notebook paths: `"My Catalogs//events"` becomes `"Catalogs (cocat-rs)//events"`. Without a project, a path means your default project (your account's own project, or "My catalogues" signed out); `catalogs.list()` prints the full path, with the project's id. Changes are stored at once: `catalogs.persist()` is not needed for them.
- **The Catalogs panel is in three sections**: My catalogues (your own catalogues, shown directly, where new ones go), Shared (projects shared with others, yours or theirs) and Reference (public catalogues, AMDA, plugin lists). A project's state (synced, offline, read-only, on this computer, open in another window...) is a badge on its icon, explained in its tooltip, instead of words after its name. Signed out, Shared says "Sign in to see shared projects". Dropping a catalogue on another project copies it. When two rows side by side have the same name but come from different providers, each shows its provider's name in grey. Notebook paths do not change: they still start with the provider's name.
- Smart catalogues whose rule searches the public catalogues now work in projects kept on this computer when you are signed in, and are read again every 5 minutes, since the public catalogues change on the server. Signed out, their tooltip says to sign in. Needs cocat-rs 0.10.1.
- `catalogs.get()` returns each event's tags and rating with Catalogs (cocat-rs), and they follow changes made elsewhere (another person, a public catalogue). Needs cocat-rs 0.10.2.
- Smart catalogues and links are read again in the background after an edit: in a big project an edit no longer freezes SciQLop for a moment (about a third of a second with 100 000 events and five smart catalogues). Needs cocat-rs 0.10.2.
- Several SciQLop windows can run at once. A project kept on this computer is open in one window at a time: the others show it as "open in another SciQLop window". Right-click it > Release in the window that has it, then > Open here in the other one. A window that crashes frees its projects. Projects on the CoCat server stay live in every window that is signed in; a second window downloads them again at each start, and shows them only while it is connected to the server. The tscat import runs once, even when two windows start together.

### Products

- For now SciQLop's main requires Speasy's main, to try its new inventory before Speasy 1.12 is released. It is installed with git, so a workspace that follows SciQLop's main needs git on the computer, on Windows too.
- SciQLop starts with far less memory, and its products are ready sooner: the products tree now reads Speasy's inventory in place instead of copying it. On a Linux machine with every archive on, the memory after the start goes from 3.5 GB to 0.9 GB, and the products are complete 3.5 s after the start instead of 11.4 s (inventories already in Speasy's cache). Paths, names and tooltips are the same.
- The products tree follows Speasy: an inventory refreshed or a Speasy virtual product registered in a notebook shows at once. Plots keep working and open folders stay open.
- Searching the products no longer freezes the window: the search runs in the background, and creates no node. Products with the same score can come in another order than before.
- Smart search (off by default) is lighter: with it on, SciQLop takes 1.5 GB instead of 4.7 GB, and adding a product no longer freezes the window for up to 0.7 s, several times in a row. Ranking by words is now Speasy's inventory's own. Your virtual products rank with the rest, as before.
- HAPI servers that Speasy fills only when needed now show in the products tree: all of them without Speasy's proxy, and those you add in Speasy's settings (`extra_servers`). They were hidden before. Open a server to load its datasets, then a dataset to load its parameters; the window stays usable meanwhile. When a server does not answer, SciQLop says so and closes the folder: open it again to retry. A template, a notebook cell, `%plot` or the AI assistant naming a product of such a server loads it first. The products search only finds what is already loaded.
- In the products search, `provider:` now takes the archive: `provider:cda`, `provider:amda`... It used to know only `Speasy` for all of them.
- Plugins: a smart-search domain whose entries take long to read can return a function from `snapshot()`: it runs in a worker. One that ranks by words itself can say so with `word_scores(text)`.
- Plugins: `speasy_provider.explore_nodes`, `make_product` and `get_components` are gone. A plugin that rebuilt an archive's nodes after changing Speasy's inventory has nothing to do any more.

### Fixes before the release

- 3DView products: dropping one on a plot no longer asks the 3DView server for its coordinate frames, which held the window until the server answered. The list comes with SciQLop, now with the Mercury frame `MESM`.
- Catalogs (cocat-rs): the tooltip of a catalogue you have not opened yet gives its real number of events, or "not read yet", instead of "0 events". A project's tooltip leaves its total out until its catalogues are read. "All events" has a tooltip: hovering it wrote an error to the log.
- **SciQLop no longer freezes at start for people who follow public catalogues.** Every public catalogue ever opened was opened and read again at each start: 20 s of frozen window and several GB of memory with a few big ones. They are now opened when you use them, from the copy on your computer, and read in the background. Links to catalogues of shared projects too.
- **Public catalogues you never opened are no longer downloaded.** With one selected, signing out, a reconnection, "Unfollow" or a search in the catalogue tree opened the ones below it one after the other, and followed them for good. If you follow some you never chose, right-click them and take "Unfollow".
- "Public catalogues here" works as soon as you are signed in, even with no project open.
- A big catalogue put on a panel while its events were still loading no longer freezes the window when they arrive.
- A catalogue listed again after a reconnection no longer looks like it is loading for ever, and the comparison window shows its events.
- Starting the installed SciQLop with `SCIQLOP_STARTUP_TIMINGS=1`, to see where the start spends its time, no longer fails with "No module named 'psutil'".
- `%%vp --debug`: the message on the debug plot is about that plot only. With the same virtual product in another panel, moving that panel replaced it.
- A plot can be widened whatever the tabs beside it. Every tab of the area counted, closed ones too: a plugin's tool never opened, such as the MSA Fit Inspector, could keep a plot narrow. In a narrow plot panel, the time bar is cut and the plots still fit.
- Properties: the adjustable inputs of a virtual product show their names again. In a pane of the usual width only the values were left.
- Drop-down lists with many entries open at once. Filling one of 1000 entries froze the window for 2 s, 5000 for a minute. A very long entry, such as a catalogue's path, now widens the list that opens and no longer the whole panel.
- `catalogs.list()` stays fast with many projects.
- **The guided tour is redone.** It now goes from a first plot to a first event: search a product and plot it, move through time, add a second one from the tree, change the look and export, create a catalog, put it on the panel, create an event, go from event to event. Next always leads somewhere: it creates the panel or plots the example for you when you only want to read. The card no longer covers what it talks about, and the tour closes the side panels it opened. "Take a tour" starts it directly.
- Side panels open again when the mouse rests on their icon, and close when it leaves. This also applies to a panel opened with a click: use its pin to keep it open.
- Guides: two new ones, "Search a product and plot it" (also behind "Show me how" on an empty panel) and "Save a panel as an image or as code". The others show the products, menus and icons SciQLop really has, and the list shows its titles in full.
- Catalogs: in Jump mode, clicking the event that is already selected goes to it. An event you had just created did nothing when clicked.
- Catalogs: a panel's right-click › Catalogs names a project ("My catalogues"), not its internal id. The catalogue tree is wide enough to read its rows.
- Memory: SciQLop warns once, without blocking anything, when the computer runs low on memory (less than a tenth of it, or 1.5 GB, left), and names the largest notebook variables. Running out ends SciQLop at once, with no chance to save. The AI assistant is told too: in its next tool result, or with your next message. It also gets a `sciqlop_memory` tool to check before loading a lot of data. The session log records memory use every five minutes, so a crash report shows whether memory ran out. The status bar meter's tooltip now says it counts every program, not only SciQLop.
- The session log now holds SciQLop's own log lines: warnings, errors and the memory lines. They only reached the Logs pane before, so a crash report never saw them.
- The launcher, which waits beside SciQLop all session, uses about 170 MB less memory: it no longer loads speasy and matplotlib.
- SciQLop works with uv 0.14, which removed an option SciQLop passed to it: creating a workspace, and installing or removing a package or a plugin, failed at once. Any older uv works too.
- `sciqlop` installed with pip starts without activating its venv first: it finds the uv installed beside it.
- `SCIQLOP_STARTUP_TIMINGS=1` also says how much memory each startup step took.
- Plots: "Edit attributes…" in a catalog event's menu opens a proper editor: label, start and stop at the top, then one row per attribute, each with its own editor (as in the catalog browser's table) and a button to remove it. "Add attribute" takes a name and a type, with the same rules as the browser. Nothing is saved until "Save event"; Cancel or Escape leaves the event as it was, and asks first if something was changed. Where the event can't be changed, the editor says why and only shows it.
- Plots: the Menu key, or Shift+F10, opens the menu of the catalog event selected on a plot (click its span to select it): the same menu as a right-click on the span. It opens at the mouse when the mouse is over the event, else at the span. With no event selected, these keys do what they did before. The Menu key can be changed in the keyboard shortcuts settings.
- Plots: right-clicking a catalog event finds it again, short events included. SciQLop measured where the click fell from the plot's left edge, and the event from the left edge of the plotting area: the two differed by the width of the y axis, so a short event was missed and the menu showed no event entries.
- Plots: a click on a catalog event never moves the event any more: an event moves only while the left button is held and the mouse has gone a few pixels. Before, a right-click or a menu could leave the event following the mouse, and growing, once the mouse came back over the plot. Finding the event under the mouse no longer needs the crosshair, and the Menu key now opens the menu right on the event's centre.
- Plugin Store updates: once a plugin update is installed, the welcome page's "plugin update available" note goes away, and the Store shows the new version. The update only runs after a restart, so both kept reading the old version, even after reloading the page.
- Plots: a plot moved into a gap of its data says "No data for … in this time range." again. Inside a product's coverage, Speasy answers a range without samples with an empty variable, which counted as data: the plot stayed blank with no word.
- Notebooks: old tscat catalogue paths work again. `catalogs.get("My Catalogs//X")` and `"Tscat Catalogs//X"` reach the catalogue imported from tscat (folders kept), instead of failing with `KeyError: Provider not found`. A project can be named in a path as the Catalogs pane shows it (`"Catalogs (cocat-rs)//My catalogues//X"`), not only by its id, and `catalogs.list()` prints the names. An unknown provider name says which providers there are.
- Catalogs (CoCat): signing in and connecting say what happens. A browser sign-in that expires or fails says so, with "Start again", instead of closing its box silently; Cancel no longer leaves an error in the log. The sign-in box says a free CoCat account is needed, made on the page that opens, and that CoCat sends a mail to check the address. "Connect" is gone: while SciQLop loads the projects, the menu shows "Connecting…" and My catalogues a note. If CoCat cannot be reached, My catalogues says so, the menu offers "Try again", and SciQLop tries again by itself every 30 s, also when it shows the last session's projects. Right-clicking a note such as "Sign in to see shared projects" opens its section's menu. Signed in with nothing shared yet, the Shared section stays, with "Nothing shared yet" and New > Project… in its menu.
- Workspaces: following SciQLop main no longer needs git, so it works on Windows machines without it. SciQLop main now comes from GitHub as a zip of its current commit, and the workspace records that commit. Without network, a workspace keeps the commit it has; a new one says GitHub cannot be reached. `install_packages("gh:owner/repo@tag")` and `%install gh:…` install the same way.
- Workspaces: finding the commit of SciQLop main or of a `gh:` package no longer uses GitHub's API, which allows 60 lookups an hour for a whole lab sharing one address. SciQLop asks GitHub the way git does. When GitHub answers but gives no commit, the message says why (private or unknown repository, unknown branch or tag, too many requests) instead of saying the network is missing.
- `sciqlop` installed with pip, or from a source checkout, starts again. It stopped at once with "cannot import name 'import_string' … circular import" (PySide 6.12 and pydantic loaded in the wrong order), and then, past that, failed while preparing the workspace with "must run on the main thread". The installers were not affected.
- macOS: a crash in a web page (welcome page, Plugin Store, agent chat) no longer closes SciQLop. Web pages ran inside SciQLop's own process on macOS; they now run apart, as on Linux and Windows. A page whose renderer dies reloads itself, and stops trying after three crashes within a minute.
- Export to PDF works again, from the panel's Export menu and from `panel.save("….pdf")`. It failed with "called with wrong argument types" and wrote no file.
- Startup: the window no longer waits for speasy's servers, and shows several seconds sooner (2 s instead of 10 s on a fast Linux machine). Each data archive appears in the products tree as soon as its server answers; a server that is slow or out of reach (5 tries of 5 s each, half a minute) no longer holds back the window or the archives before it. Batch scripts, notebook cells, agent tools and plugins built on the speasy plugin wait for the products by themselves, so a product named by its path is always found. Catalogs (cocat-rs): catalogues and events the server sends right after signing in are no longer read until a catalogue is used; they froze SciQLop for up to 4.5 s.
- Startup: about 0.7 s faster before the window shows. seaborn is no longer imported at startup (only a plot panel's colours use it), and the speasy product tree reads each product's components once. Set `SCIQLOP_STARTUP_TIMINGS=1` to have each startup phase, each plugin, the workspace `uv sync`, and every stall of the window over 100 ms in its first 30 s written to the session log.
- Welcome page: the quickstart cards have equal widths and clearer icons; "What's new" shows its first two items when folded, and "Show all" says how many there are; "Up to date" is a quiet line instead of a band at the top.
- Welcome page and Plugin Store: cards have a soft outline and lift slightly under the mouse instead of zooming over their neighbours; thumbnails are no longer faded at the bottom; template cards look like the other cards and "Import a template…" has a proper card; section titles line up; in the store the current tab is underlined and long descriptions end with an ellipsis.
- Date and time fields: the up and down arrows are drawn like those of number fields (they showed as a broken glyph). The calendar of the time bar and of the catalog date editor follows the theme: no red weekends, no week numbers, no grid, themed arrows.
- Themes, third pass: a selected row is a tint of the accent colour under normal text instead of a saturated bar with white text; rows under the mouse get a neutral tint; the time bar's step buttons are flat until the mouse is over them.
- Themes, second pass: ticked checkboxes and radio buttons are drawn in the accent colour; tabs are flat with an underline; tables show row lines only; a tree's selection covers the whole row; sliders, group boxes and date fields are styled; buttons use a neutral fill so the accent colour only marks the main action. The scroll bar handle no longer vanishes under the mouse in the light themes.
- The CPU and memory meters in the status bar are readable: their text changes colour where the bar is filled.
- Themes: the controls look less dated in every theme. Buttons, fields and lists are taller, corners are rounder, outlines are softer and turn to the accent colour under the mouse, the default button of a dialog is filled, table headers are flat, scroll bars are a little wider.
- Themes: labels, checkboxes and radio buttons no longer paint their own background. They showed as lighter bands on toolbars and dialogs, for example "Zoom limit:" in the time bar.
- Themes: a selected row in a tree, list or table stays readable when its window is not the active one (a dialog or a floating panel has the focus). In the six light themes it was white text on a pale fill.
- Catalogs (cocat-rs 0.11): an event edited so that it stops before it starts is not saved; the status bar says so and the event goes back to its times. The other edits made at the same moment are kept.
- Catalogs: `catalogs.save()`, `create()` and `add_events()` keep the meta and identity of a list of speasy events (for example the events of `catalogs.get()`, edited). Each was read as a bare start and stop, so its meta was dropped and it became a new event.
- Catalogs: changing an event's tags or rating (in the table, or with `catalogs.save()`) is kept. It was stored beside CoCat's own tags and rating, so the old value came back at the next read and collaborators never saw the change. Removing them works too.
- Agents: links in the agent's replies work. A file of the workspace opens in the JupyterLab pane (a notebook as a notebook), a web link opens in your browser, and a link to anything else says why it can't be opened, under the chat.
- JupyterLab (jupyqt 0.7.0): images, PDFs and SVGs open in the JupyterLab pane, and notebooks start on SciQLop's kernel without asking which kernel to use. A file opened from an agent's link appears in the running Lab without reloading it.
- JupyterLab: PDFs opened in the JupyterLab pane show again instead of a blank white page (jupyqt 0.7.1).
- JupyterLab: the JupyterLab pane reloads itself when its web renderer dies, instead of staying blank (jupyqt 0.7.2).
- Agents: closing SciQLop stops the agent processes started by the Agents panel. They were only stopped when a session was replaced, so one could keep running after SciQLop had quit.
- "Restart now", opening another workspace and the store's restart now ask about unsaved catalog changes and running jobs, like closing the window does. They used to quit directly and the edits were lost. Answering No keeps SciQLop open.
- Muted text is readable on dark themes: "Add a product to this panel", the tour's "1 / 14" and the hints in Settings were drawn in half-transparent black. A theme that sets no `PlaceholderText` colour now gets its `UnselectedText` colour.
- Deleting a workspace now says what is lost: its folder, notebooks and saved files included. The buttons are Delete and Cancel.
- The time bar's duration box shows the real length of the window after a zoom (for example "3d" or "2.53h") and the step buttons move by that length. It showed the nearest preset and the next step shrank the window to it. The box can be typed into: "90m", "3d", "1.5h", "45s".
- The palette's "Set time range" is now "Set time range for new panels", which is what it does, and confirms in the status bar.
- A workspace that cannot be prepared at start-up says why in plain words above the traceback: no network on a first start (with the proxy setting to check), or a broken environment (with how to reset it).
- Edit mode on a panel with no catalog that accepts events is no longer a dead end. The "Add to:" box stays, greyed out, reading "No editable catalog on this panel", and a "New catalog…" button creates one, shows it on the panel and selects it, so Shift+click works right after.
- The catalogs tutorial has two new sections: downloading data for each event with Speasy (`spz.get_data(product, catalog)`), and computing a quantity per event (mean field strength and magnetic shear) that is stored back in the catalog as columns.
- The tutorials and the MMS examples were run cell by cell in SciQLop and corrected. The MMS dayside example compared a velocity in GSE with a magnetic field in GSM; the data manipulation tutorial called eV/m³ an SI pressure, and its plot of fill values showed none; the MMS demo's filter assumed the wrong sampling rate; exported pictures could be saved before the data arrived.
- The tutorials are rewritten in plainer words, follow one order from the first plot to long scripts, and cover more: four new ones on styling plots, interval timelines, orbits and planetary scenes, and scripts and long jobs. The GUI tour has new pictures. They also say what surprises people: times are UTC, a long range loads one day at a time, products made in a notebook are gone when SciQLop closes, and where to look when a layer draws nothing.
- The catalog functions `save`, `create`, `add_events` and `remove_events` say in their documentation that the change stays in memory until `catalogs.persist(path)`. The README example and the catalogs tutorial now show `persist`.
- The start date box of a panel applies a typed date when you press Enter or leave the box. Each digit used to move the panel and start a download. The box now shows "UTC", and the flash that points at it on a new panel uses the theme's highlight colour, not red.
- A settings file with a value that cannot be read keeps its other values: only the bad ones go back to their defaults. The original file is kept next to it with a `.bad` extension, and SciQLop says once at start which settings were reset. The whole file used to be replaced by defaults, silently.
- The settings window refuses a value that breaks a rule, such as a low percentile above the high one, and says why under the field. It used to save it, and the next start reset the file.
- New File menu: New plot panel (Ctrl+N), Switch workspace… (shows the welcome page) and Quit (Ctrl+Q). Both shortcuts can be changed in Settings › Keyboard Shortcuts.
- The Help menu now has Documentation and tutorials, Take a tour… (moved from Tools), Report a problem… and About SciQLop, which shows the version. Profiling and Reload theme moved to Help › Troubleshooting.
- The getting-started tour no longer starts by itself. At the first start SciQLop asks once, "New here? Take the guided tour, or watch the short guides first", with Take the tour, Watch the guides and Not now. A tour left with Skip or Escape is no longer listed as completed.
- Welcome page: with only the default workspace, Examples and Templates start open. The news banner holds five plain lines about this version and stays closed once dismissed. The quick-start row starts with New plot panel.
- The Logs pane takes its background and text colour from the theme; it was white with yellow text. Lines no longer repeat the level, and the source file and line number show only in debug mode. The session log file is unchanged.
- Guides: seven short animations that each show one manipulation in a simplified window (add a panel and set its time range, plot a product, choose where a dropped product goes, show a catalog, create an event, go from event to event, resize or delete an event). They are under Help › Guides and in the command palette as "Guide: …". The welcome page has a "Watch the guides" card. An empty panel offers "Show me how", and a "?" next to a panel's Catalog mode box opens the guide for the current mode. They take the colours of the current theme and need no web view.
- Plugins can add guides: `register_guide(Guide(id, title, caption, path, keywords, contexts))` from `SciQLop.components.guides.registry` (extension point `sciqlop.guides`), and place a `GuideButton(context)` in their own widgets. The drawing kit is `SciQLop.components.guides.authoring`, and the bundled agent skill `sciqlop-gesture-guides` explains how to make one. Provisional, like the rest of the plugin API.
- Each line SciQLop writes to its log no longer holds the window up for about 7 ms: opening and closing panels, and anything else that logs several lines, is a little quicker.
- Plugin Store: an install, update or removal asked for while another is running waits for its turn. It used to fail with "An update is already in progress". Updating SciQLop itself waits too. Each plugin shows its own progress ("Waiting…", then "Updating…"), error and restart notice; they could appear on the page of another plugin.

### Agent chat

- An agent runs a cell of a notebook: its outputs go under that cell, even if cells were added or removed above it meanwhile. They went under whichever cell had its number.
- Agents find products by words (`sciqlop_products_tree` with `search`) and virtual products by a part of their path, name the panels they make, and are told which axis each curve is drawn on, which product each fetched variable comes from, and why there is no active panel.
- Agents: a spectrogram in a panel built by an agent keeps its logarithmic colours. A transform has the last time asked, as an ephemeris does.
- Fixed: the pictures an agent looks at or makes, such as a screenshot of a plot, show in the chat while it works. With Vibe they never showed. With Claude they showed only once the conversation was loaded again (Claude plugin 0.2.9).
- Agents: cancelling a background job stops the program it runs, not only the shell around it, and the job is then "cancelled" instead of "running" for ever.
- Agents: `sciqlop_show_figure` returns the figure of the last cell the agent ran. The kernel closes figures when a cell ends, so it never found one.
- Agents: a plot's message (an error, "No data") comes with its screenshot; the image alone leaves it out.
- **Sign in to an agent from the chat.** When Mistral Vibe needs you to sign in, the chat says so with a "Sign in" button: your browser opens Mistral's page, then your models are listed and the message that was refused is sent by itself. No terminal, and no restart of SciQLop. A sign-in done in a terminal counts at your next message. Any agent that speaks ACP and offers a sign-in gets this.
- **Claude Code updates are offered in the chat** (Claude plugin 0.2.7). An outdated Claude Code lacks the latest models. When a newer version is out, the chat says so with "Update" and "Not now". Answers in progress are not cut, and your next message uses the new version. An agent plugin can offer its own program's updates the same way (`available_update`, `install_update`).
- **One tab per open conversation, whichever agent it is with.** You can work with Claude and Vibe side by side, or with two conversations of the same agent, and switch with a click. Each tab says what its conversation does: working, new answer, needs you. It stays open until you close it. "+" asks which agent to start with.
- **The conversation list shows every agent's conversations**, each with the name of its agent. It no longer freezes SciQLop while an agent reads its list, which took 2.5 seconds with Vibe.
- **You are told when an answer is ready or an agent needs you.** The chat's icon has a mark: a ring while an agent works, a dot for a new answer, a number for conversations that wait for you. If you don't look at the conversation, SciQLop shows a notice; if you use another application, your desktop does. A click opens the conversation. Settings › Agent chat › Notifications limits this to when an agent needs you, or turns it off.
- To save memory, the program of a conversation left alone for ten minutes is stopped. It starts again when you come back.
- **Undo what the agent did to your plots.** An answer that changed a panel says so ("Changed Panel0") and has an Undo button. It takes back exactly what the agent did: plots and curves added, removed or moved, the time range, log axes, new panels. What you did since stays. A plot whose data came from Python can't come back, and the chat says so.
- **Drag things into the chat**: products or folders of the products tree, events, catalogues, files. Each becomes a name such as `@b_gse`, and the agent is told exactly what it is. A text or an image can also be dropped on the conversation, not only in the box.
- macOS: a file copied in Finder and pasted into the chat is given to the agent. The chat took the picture of the file's icon instead, for image files too.
- A name in your message, such as `@notes.md` or `#Panel0`, tells what it stands for when the mouse is on it: for a file, where it is.
- **Times and products in an answer are links.** A click on "2015-10-16 13:00–13:10" shows it in the plot panel you used last. A click on a product offers where to plot it.
- **"Ask the assistant…"** in the right-click menu of a plot, an event, a catalogue or a product names it in the chat. You write the question. The command palette has it too.
- The question before an agent runs or deletes a notebook cell shows the code of that cell, not only its number.
- Fixed: "New conversation" could go back to an agent's default model (opencode, Vibe, Kimi, Antigravity) while the button still named yours.
- **Run the code of an answer where you read it.** Each block of code has Copy. Python code also has Run, which runs it in SciQLop's Python session and shows its output and figures under the block (press Stop to end it), and To notebook, which adds it to a notebook of the workspace. A notebook open in JupyterLab keeps the changes you didn't save.
- An empty conversation offers up to four things to ask, from what is on screen. A click puts the text in the box, it isn't sent.
- Fixed: Python code with `await` always failed when an agent ran it.
- Fixed: interrupting the Python session while it had nothing to compute ended it for good.
- **A new layout, close to the chats you know.** The top line has the conversation list (☰), the conversation's name (click to rename it), "New conversation" and a menu. The agent and its model, what it may do, and how full its context is are in the input box. It all fits in 400 pixels.
- In a narrow chat, the conversation list opens over the chat and folds away once you pick a conversation. With room, it stays beside the chat.
- **Enter sends the message**, Shift+Enter starts a new line. Ctrl+Enter still sends. The input box grows with its text, up to eight lines.
- Images show as small pictures above the text, each with ✕, instead of `[image:…]` in the text.
- Your messages are bubbles on the right. Wide tables and code scroll alone.
- The price of a conversation shows only when it is billed. Agents can mark it as an estimate, for a subscription: the details then say what it would have cost at API prices (#155).
- **Name things instead of describing them.** In the input box, `@` lists products (with the same search as an empty panel), catalogues and files of the workspace. `#` lists what is on screen: the current panel, its time range, the selected event, the other panels, your variables. `/` lists the agent's commands with what they do. Pick with ↑ ↓ and Enter, Tab or the mouse; Esc closes the list. The text keeps a short name such as `@b_gse`, and the agent is told the exact path or times.
- "This panel" is now the last panel you worked in. Before, with several panels open, the agent could not tell which one you meant as soon as you clicked in the chat.
- Messages can be sent while the assistant answers: they wait above the input box, in order, and can be edited or removed. After Stop or a failed answer they stay there until you press "Send now".
- What you type stays with its conversation: open another one or another assistant, come back, and the text and images are still there. What was not sent when SciQLop quits is in the prompt history (↑).
- A message sent with Ctrl+Enter during an answer was lost. It is not any more.
- A message sent while another conversation was still loading went to the previous one. It now waits, and goes to the one you opened. If that one can't be opened, you get the previous one back and the reason.
- Stop always stops: an assistant that does not react within 3 seconds is replaced, and the conversation goes on with the same model. Permission questions still open are closed with it.
- An answer cut short (refusal, output limit, too many steps) is shown as an error.
- Permission questions show the assistant's words as plain text, and name the tool the assistant really uses instead of the title it gives to the action. Vibe's questions now say what is asked. One action is asked about once.
- Albert and GitHub Copilot: no error message any more after each answer.
- The prompt history can no longer be emptied when the disk is full while it is saved.
- What an assistant asks shows as a card above the input box, no longer as a pop-up. It says in plain words what it wants to do, and shows the whole code, command or file change. "Allow for this conversation" stops it asking again about that tool of SciQLop. A double click can't answer two cards.
- A conversation that waits for you while you look at another one says so above the input box, with a "Show" button. With the chat folded away, SciQLop's status bar says it.
- Choosing "Read-only" refuses the permissions still waiting.
- "Read-only" and "Ask before changes" hold for Mistral Vibe too. It used to change files without asking when its own settings accept edits.
- Only the assistant SciQLop started can call SciQLop's tools. Before, any program on the same computer could.
- What an assistant does reads in plain words, one line per step: "Plotted a product: FGM b_gse". Each line says whether it went well, failed (and why) or still runs. A click shows what it was given and what came back. Once the answer is there, more than three steps fold into one line: "7 steps, 1 failed".
- An action refused in "Read-only", or that you didn't allow, says so in the conversation. Before, some assistants just stopped there without a word.
- An assistant's plan shows as a check list. Its thinking folds into one line.
- A failed answer has a "Try again" button, and every message a "Copy" button.
- The "Activity" setting of the chat is gone: steps are always short, and open one by one.
- The conversation is always drawn as a web page; the plainer Qt version and its "Transcript renderer" setting are gone.
- The conversation's scroll bar follows the theme. It was bright grey, also in the dark themes.
- "Chat settings…" in the chat's ⋯ menu opens the settings on the chat's section. How many recent conversations are listed, and the NASA ADS token, no longer need "Show advanced settings".
- The chat has one text size, the application's: the conversation was bigger, and on macOS the title and the names of the agent and mode were smaller. Its symbols are drawn icons, big enough to see.

### Batch mode
- `sciqlop --batch script.py [args...]` runs a Python script inside SciQLop with no window, then exits with the script's exit code. The script uses the usual API: build panels, set the time range, `panel.save("ql.png")`, in a loop if needed. Relative paths are relative to the folder you ran the command from. It needs no display: Qt renders offscreen unless `QT_QPA_PLATFORM` says otherwise, so it runs in a container or a cron job. Arguments after the script name are passed to it in `sys.argv`; `-w` picks the workspace as usual.
- `sciqlop --no-webengine` starts SciQLop without its embedded browser (Chromium): the welcome page and plugin store stay blank, the agent chat says that it needs the browser, and no browser processes run. `--batch` runs without the browser by default. A script that needs it can turn it back on with `--webengine`, placed before `--batch`.
- When a `--batch` script ends, SciQLop shuts down like a normal quit: plugins close and save their state. It does not ask about running jobs or unsaved catalogs. Instead, it prints a warning naming the catalogs whose unsaved changes are lost.
- A panel saved from a `--batch` script was a thin strip: 727×50 pixels for one plot. The hidden window was never laid out. Batch mode now lays it out off-screen at 1920×1080, so a saved panel has a usable size.
- `panel.save(path, width=..., height=..., scale=...)` picks the image size. `scale=2` doubles the resolution of a PNG, JPG or BMP. A PDF takes `width` and `height` only.
- `panel.settle(timeout=None)` waits until a panel shows its data, ready to export. It raises `TimeoutError` if the panel is still loading after `timeout` seconds; with no timeout it waits as long as it takes.
- `panel.wait_for_data()` and the agents' `sciqlop_wait_for_plot_data` returned as soon as the download ended, before the plot had drawn the new data and rescaled its axes. An export made right after could show the old axis range, with the loading marker still in the legend. Both now wait until the panel has settled.
- `capture_window()` now shows the plots in batch mode. On a headless (offscreen) platform the plots came out blank, because they draw through the GPU path, which isn't available there.
- Batch sessions no longer start the guided tour. It had no one to follow it and covered the screenshots.
- A batch run no longer ends with "loop ... is not the running loop" and "Task was destroyed but it is pending" on the console. The exit code was already right.
- At shutdown, the welcome page's background checks (plugin updates, new releases, featured plugins) could raise "Signal source has been deleted" when they finished after the page closed. They now drop their result quietly.
- JupyterLab opens from a batch script started with `--webengine`. Batch mode doesn't start the Jupyter server, and opening Lab raised "Call start() before requesting widget or browser". The server now starts the first time Lab is opened.
- `PlotPanel.save()` now exports at the screen's pixel ratio by default, so a PNG matches what is on screen. Before, a HiDPI display gave an image at half its resolution.

### Plotting

- An `Ellipse` or a `Pixmap` shows at once. It waited for the plot's next redraw, a mouse move for example.
- `Ellipse` draws in data coordinates again. The box was read as pixels, far outside the plot, so nothing showed; only ellipses placed with `CoordinateSystem.Pixel` did.
- A panel opened from a template has the name of the template. It was called `Panel3`.
- A template that doesn't say whether an axis is logarithmic leaves it as the product has it. It made the colours of a spectrogram linear.
- The debug report of a virtual product that returns a spectrogram describes its values. It described its energies or frequencies.
- Properties lists only the panels that are open in SciQLop. A plot that a plugin draws in a window of its own, such as MSA's fit inspector, showed there as a "Panel" that could not be found.
- `panel.time_range` warns when it asks for more than the panel's zoom limit (1 day by default), and says how to lift it. Before, asking for a month silently showed a day.
- `panel.remove_plot(index)` removes a projection plot too. It raised `RuntimeError`.
- Saving a template of a panel with a projection made from Python no longer fails: that plot is left out, with a warning in the log.
- Right-click a plot to edit it without the inspector. "Properties" lists the plot and its visible axes, then one submenu per curve with its components (B ▸ Bx, By, Bz); a curve of one component, or a spectrogram, is one entry. "Inputs" lists the curves that have adjustable inputs. Each entry opens the inspector's own editor in a small window at the mouse. Escape closes it, and it closes by itself when what it edits is removed. A value typed in an inputs box just before closing it is no longer lost; this also fixes the inspector's box.
- Catalogue events whose start is their stop show as a clear line on plots. A span's edges used to be as see-through as its fill, so such an event was hard to see on an empty plot. Settings › Catalogs › Spans › "solid edges" picks which events get solid edges: events without duration (the default), all events, or none. Open panels follow the change at once.
- Copy Python code › "as a notebook (matplotlib)": the catalogue events the panel shows are drawn too, on every plot, in their colours on the panel (per catalogue, or per attribute). They come as a small table at the end of the snippet, one line per event in the panel's time range. An instant event is a line. A catalogue whose events are hidden is left out.
- Export › Copy Python code is shorter. It offers "Whole panel", "Whole panel as a notebook (matplotlib)" (one figure, one subplot per plot, in panel order, sharing the time axis over exactly the panel's time range; spectrograms and line plots line up, their colorbars sit in a column of their own) and, after a right-click on a plot, "This plot (<curves>)" and "This plot as a notebook (matplotlib)", one snippet that plots all of the plot's curves on one figure. The "Plot N" items and the list of every curve of every plot are gone.
- Copy Python code: a product, curve or plot name can no longer break out of the copied snippet. A name with a line break or a quote could end a comment or a string, and the rest ran as code when the snippet was pasted. Names are now written as Python strings, and comments stay on one line.
- Copy Python code: the "Whole panel" and plot snippets import the function behind each virtual product they plot (once per function), so they work in a fresh session. A function that cannot be imported by name (defined in a notebook cell) gets a comment saying to re-run that cell first.
- Plotting: data with more than one axis besides time, such as a particle distribution, is no longer refused by the plot. An editor opens over the plot first, one row per axis (name, unit, range): keep it, pick one value, or sum, average or integrate it, over the whole axis or between two values. Keeping one axis draws a spectrogram, keeping none a line. Right-click › Reduce opens it again, also on any spectrogram (integrate over energy to get a line). The choices are the template's `reduce` list, so saving the panel keeps them, and the notebook (matplotlib) export reduces the data the same way with speasy's `apply_operations`.
- Plotting: the reduce editor can show a phase space density kept along its energy axis as an energy flux, so it looks like the instrument's omni spectrogram: f × 2E²/m² for protons, electrons, alpha particles or O⁺ (in keV/(cm² s sr keV)), or f × E² alone when the particle is unknown. Offered only when the data's unit is a phase space density (s³/cm⁶, s³/m⁶, s³/km⁶) and the kept axis is in eV, keV or MeV. On MMS FPI ions it matches the omni product within 20% (the editor averages angles without solid-angle weights).
- Panel templates: a product can carry `reduce`, a list of data reductions (`[{op: mean, axis: phi}, {op: mean, axis: theta}]`; `isel`, `sel`, `sum`, `mean`, `integrate`), next to its knobs, in v2 and v3 templates. SciQLop keeps it when it reads and saves a template, and applies it to the data before drawing it: a 3D particle distribution averaged over its angles shows as an energy spectrogram. SciQLop applies them with speasy's own template code, so a template reduces the same in SciQLop and in speasy's quicklooks. An unknown operation shows as an error on the graph; with a speasy older than its data-reduction release, the product is drawn unreduced and the log says why, once.
- `panel.plot_product(product, time_offset=seconds)` draws a product shifted in time: data is fetched `time_offset` later and drawn at the panel's time, e.g. 27 days to overlay the next solar rotation. The legend says it is shifted (`B (+27 days, 0:00:00)`), and panel templates keep the shift.
- Everything the Properties panel edits can now be set from Python, so notebooks and the agent can do what a user does by clicking. `graph.lines` gives each line of a graph, with its colour, width, dash style, marker, marker size and colour, and visibility; the same settings on the graph apply to all its lines. `plot.axis("y")` styles an axis label, its tick labels and its autoscaling. Plots gain `name`, `crosshair`, `equal_aspect_ratio`, `scroll_factor`, `auto_scale` and the legend font and colour. Colormaps gain their gradient, log colour scale, contours and y autoscale; 2D histograms their bins and normalisation. A panel can be renamed with `panel.name = ...`.
- An XY curve plotted without `labels=` now takes `line_style=` and other styling straight away. Its lines only appeared once its data had been processed, so styling applied right after plotting was silently lost.
- An axis label or log scale you set now stays. When a product's data arrived, its metadata overwrote them. The plot-templates tutorial lost its log scales this way, and a label set right after `plot()` was replaced by the product's own label. Labels and scales you never touched still follow the metadata.
- The metadata labels of a product loaded from a background thread could fail to appear. They are now applied on the GUI thread.
- A panel holding only a sub-panel no longer shows its "Add a product to this panel" overlay on top of the sub-panel's plots.
- A layer's markers are named after the layer in the legend, instead of "Component 0".
- A layer that reads a product's data (`data: Vector` and the like) now gets only the samples on screen. It used to get everything the plot had loaded, including data fetched ahead around the view, so a "maximum on screen" marker could land outside the plot. Such a layer also reruns when you pan over data already loaded.
- `panel.add_layer(layer, t=…)`: an input drawn on the plot (a time cursor, a time window, a threshold line) now starts where you ask. The cursor and the window started at their default and ignored your value; the threshold line was drawn at its default while the layer used your value.
- A panel template saved as YAML can be loaded again. Saving wrote the axis ranges in a form the loader refuses, so "Import template" failed on any YAML file it had exported. YAML templates exported by older versions load too.
- A coordinate system chosen for a product (for example SSC orbits in GSM) now crosses to the Speasy proxy and back. The proxy reads it as a product field; SciQLop sent it among the product's other inputs, and dropped it when loading a proxy link.
- Templates keep both y axes and which one each graph draws on: a spectrogram's energy axis (right) and lines on the left or right axis. Before, only the left axis was saved, so a spectrogram lost its energy scale and range, a proxy link forced that axis to linear, and a line moved to the right axis came back on the left. A saved linear axis is now restored too. Templates and proxy links saved before this change keep each graph on its default axis, so their spectrograms stay on the right. Your saved templates are upgraded to the new format the first time SciQLop lists them.
- Projection plots draw again. `panel.plot_data(t, xyz, plot_type=PlotType.Projection)` and products with more than three components, such as an MMS position with its magnitude, gave three empty panes with no error. A projection now uses the first three components. Data with fewer than three components raises an error instead of drawing nothing.
- On a projection plot, every pane's legend now shows the graph's name: the product's name, or `name=` given to `plot_data`. The component names label the pane axes. Before, `name=` was ignored, each pane's legend showed one component, and the axes had no titles.
- Planetary scenes: `panel.plot_scene("Earth environment")` draws the planet and its magnetopause and bow shock, summarised over the panel's time range; `add_trajectory("MMS1")` adds an orbit, converted to the scene's frame and unit. Earth, Mars and Mercury are built in; plugins register their own bodies, models and scenes.
- Earth boundaries driven by the measured solar wind: "Shue 1998 (OMNI)" and "Jelínek 2012 (OMNI)" read OMNI 1-min pressure (and IMF Bz for Shue) over the plotted range, so the min/max band shows how far the boundary moved. Pick them in Models/Earth or with `set_boundary("magnetopause", "shue1998_omni")`; the nominal models stay the default and work offline. A time with no OMNI data has no section.
- `scene_plot_of(plot)` (in `SciQLop.user_api.scenes`) gives back the scene plot behind a plot from `panel.plots`, a drop or a template, so `set_frame` and `add_trajectory` work on it too.
- Products tree: Scenes/ and Models/ entries; drop a scene on a panel, a model on a scene plot, a spacecraft position on a scene plot.
- Scene plots show their XY, XZ and YZ planes (they showed XY, YZ and ZX).
- A section a plugin adds to the Properties panel is listed under its title in the inspector tree; it showed its id (e.g. `sciqlop.scenes.frame`).
- Scene plot curves are named after what they show (Earth, Shue 1998 … min, MMS1) in the inspector tree, instead of Curve52 or Projection7.
- A scene plot shows its legend on the first pane only; the same legend repeated on all three hid much of the scene.
- A download that fails says so in plain words on the plot, with the server's name: "Could not download the data: amda.irap.omp.eu could not be reached. Check your connection, or try again later." It used to show the network library's message. The full error is still in the Logs pane.
- A plot says "No data for X in this time range." when a product has nothing in the visible window. The note hides itself after a few seconds; Settings › Application › Plotting › "No data notice" turns it off or keeps it until data comes.
- Several products on one plot each keep their own message. The last message used to replace the others, and one product recovering erased another one's error.
- A failed export says what failed and what to try ("You are not allowed to write there. Choose another folder."), with the full error behind "Show Details". It used to show only the system's message. The same for saving an agent transcript.
- A catalog error stays on the status bar until the next message and is recorded in the Logs pane. It used to vanish after 8 seconds with no trace.
- Opening a template says on the status bar which products it could not find. They used to be skipped with only a log line.
- Saving a template under a name that already exists asks before replacing it. Importing a template checks the file first: a file that is not a panel template is refused with an explanation and nothing is copied.
- A plugin install, a removal or a SciQLop update that fails leads with a plain sentence when the cause is a known one: it does not work with the packages already in the workspace, the package index could not be reached, no such package, no write access, disk full. The installer's own reason follows. The full command line is no longer shown; it is in the Logs pane.
- Adding a package to a workspace on the welcome page shows "Installing…" while it runs, then says "Installed X", "Already in this workspace" or "Could not install X" with the reason. The reason stays in the workspace details. It used to show nothing while installing and nothing on failure. Adding an example says which workspace folder it went to.
- A wheel added to a workspace by its file path no longer breaks the workspace at the next start. The path was written as it was into the workspace's project file, which only accepts the `name @ file://…` form, so every start failed to sync with "project.dependencies must be pep508".
- A virtual product error on a plot names the product once. It read "b_mag: b_mag0: …", the second name being an internal one. A wrong number of columns now says what to change: "Return 3 columns, or declare it MultiComponent with one label per column."
- Dropping the wrong thing on a scene says what to do. A product with no coordinate frame: "… does not say which coordinate frame it is in (no COORDINATE_SYSTEM), so it cannot be placed in a scene. Drop a spacecraft position instead". A model of another planet: "Vignes 2000 MPB is a Mars model: drop it on a Mars scene. This scene is for Earth". The messages no longer start with "FrameError:" or "ValueError:".
- A boundary model re-registered under another label moves in the products tree; the entry at its old label stayed behind.
- A scene plot can switch frame: pick it in the plot's Properties panel (the frames centred on its body, e.g. GSE, GSM, SM for Earth) or call `scene_plot.set_frame("GSE")`. Boundaries and trajectories are redrawn in the new frame, and saved templates keep it.
- A 3DView spacecraft dropped from the speasy tree (cdpp3dview/ACE) onto a scene plot was refused with "has no COORDINATE_SYSTEM". It is now fetched from 3DView in the scene's frame.

### Updates

- A new SciQLop release no longer always means downloading a new installer. When your installer can run the new release, the welcome page offers "Update this workspace". It installs the release and the dependency versions it needs in the background; restart to switch to it. A new installer is proposed only when the release needs one: a newer launcher, a different Python, or startup code the old installer lacks. This works from installers of this version on. Older installers still get the download link.
- A workspace can no longer be switched to a release its installer cannot run. "Reset environment" moves a workspace to the newest release the installer can run, not the newest release. A workspace's version badge only shows "outdated" for such releases.
- New setting, Settings › Workspaces › "SciQLop version". "Latest release" is the default. New workspaces start on the newest release your installer can run, and the welcome page offers in-place updates. "Installer's version" keeps workspaces on the version your installer came with. A newer release then shows a link to the new installer. Once it is installed, the welcome page offers to move the workspace to it. Existing workspaces keep their version in both modes until you update them.
- Release candidates: set Settings › Workspaces › "SciQLop version" to "Latest release candidate" to try a new version before it is released. The welcome page then offers candidates as updates, new workspaces start on them, and the version picker lists them as "(release candidate)". Only candidates newer than the latest release are shown; once the release is out, you are offered it like everyone else. Other workspaces can stay on the release. The release routine is in `docs/releasing.md`.
- Each release says which installers can run it, in `pyproject.toml` under `[tool.sciqlop.launcher]`. When the native launcher or the bundled Python changes, a test fails until `minimum` is looked at.

### Dependencies

- uv 0.11 to 0.14. uv removes options in its 0.x releases, so a newer one is allowed once SciQLop is tested with it.
- Speasy 1.11.0 at least. Frame rotation matrices now come from speasy's 3DView provider (`cdpp3dview/Transforms/<frame>`), in one place for scenes and the AI assistant's `sciqlop_transform` tool, and speasy keeps them in its cache. They stay out of the products tree: a 3×3 matrix is nothing to plot. The assistant's matrices name their frames the speasy way (`COORDINATE_SYSTEM` to `TARGET_SYSTEM`), no longer `from_frame`/`to_frame`. Scenes read a 3DView trajectory's frame from the tag speasy now puts on it, where SciQLop used to parse it out of the description.
- Speasy 1.10.0 at least. It brings the data reductions that panel templates use (`reduce`), so a template's product is now always drawn reduced. Speasy no longer needs astroquery; pycdfpp moves to 0.20 and pysciqlop-cache to 0.4.
- jupyqt 0.8.1 at least:
  - A cell shows what it prints while it runs, and a plot shows without `plt.show()`.
  - JupyterLab opens web links in your browser. Its copy buttons, printing and full screen work, and renaming a notebook onto another file asks first.
  - In the agent chat, the text and pictures of a run come in the order the cell made them.
- SciQLopPlots 0.54.1:
  - Contour lines on spectrograms and 2D histograms go through the data, as in matplotlib. They followed the edges of the coloured cells, up to half a cell away. Each line has one label, and moving around a map with labelled contours is about 3 times faster.
  - A spectrogram on a logarithmic x axis draws its columns where they belong.
  - Lines and scatters whose x is not sorted show all their points, and no longer lose some when you zoom in.
  - Dragging a span starts after 3 pixels and catches up with the mouse; the crosshair follows it during the drag.
  - An image drawn on a plot takes the width and height it is given.
  - A plot added to a panel gets a fair share of the height, and a parametric curve given only a name shows it in the legend.
- SciQLopPlots 0.54.0. The product search shows only what matches: with smart search on, products listed before its answer came stayed in the list, matching or not.
- SciQLopPlots 0.53.1, with PySide6 6.12.0 and PySide6-QtAds 5.1.1.1 (the build for PySide6 6.12). SciQLopPlots 0.53 reviewed its whole Python API: wrong arguments now raise an error where they used to be ignored, and several names were renamed (the old ones still work, with a warning). 0.53.1 fixes span clicks and drags, and says which time is under a pixel of a plot.
- PySide6 6.12.0 destroys twice the widgets of a row that was filled before being added to a window's layout ([PYSIDE-3479](https://bugreports.qt.io/browse/PYSIDE-3479), fixed in 6.12.1). SciQLop corrects this at start, for its own code and for plugins, on 6.12.0 only.
- agent-client-protocol 1.x works: the agent panel builds its messages without the helpers that 1.0 removed. Any release from 0.12 to 1.x is accepted.
- SciQLopPlots 0.52.0:
  - A curve plotted without labels can be styled right after `plot()` (line style, colour, width, markers). Before, the style was silently lost until the data came back.
  - A projection plot in a panel that syncs its time axis no longer crashes SciQLop.
  - Scene plots keep their fixed ±extent when the first data arrives, and the rescale shortcut works on them again.
  - A PDF export fills the panel background, like PNG. Time labels no longer run together on narrow plots.
  - While dragging a product over a panel, the handle between two plots no longer accepts a drop that would be lost.
- SciQLopPlots 0.51.3:
  - Showing a new message on a plot overlay that is already on screen now redraws it with the new text and level. It used to keep the old one until cleared.
  - Lines of large, gap-free data (for example MMS FGM survey) no longer break into dashes at some zoom levels.
  - The colour bar spans the data area only. It used to run past the x axis and cover the last time label.
  - A plot made before its time range was set fits its data. A stale fetch for the panel's previous range used to take the plot's one-time fit, leaving the axis at 0..5.
  - Axis and colour-bar labels too long for their plot are shortened in the middle, instead of being cut at both ends.
  - A sub-panel follows its parent panel's time range, and plots side by side all keep their time labels.
  - Reference curves on projection plots show their name, and the linked time marker appears once their data has arrived.
  - `dsp.spectrogram(..., overlap=0)` now means no overlap. Leaving `overlap` out still gives half a window.
  - Saving a plot that is on screen keeps its lines and fills.
  - The default grid is dotted on screen too, as it already was in exports.
  - Spans are no longer framed in black in exports, dashed span borders are dashed on screen, and a span on a lower layer stays under the data.
  - Escape cancels a zoom or selection rectangle.
  - Changing a colormap keeps a colour range set by hand.
- SciQLopPlots 0.50.1. `TimeRange(start, stop)` accepts `np.datetime64` of any unit. Before, units coarser than nanoseconds raised `TypeError`, and nanoseconds were read as seconds, which put the range billions of years away (#150). Moving the mouse over a plot no longer aborts SciQLop when a text item sits far outside the view, for example at a time with no data (#151).

### Virtual products

- `out_of_process=4` lets a plugin's process answer up to four requests at once, so slow downloads no longer queue one behind the other. `out_of_process=True` still answers one at a time. The callback must be safe to run in several threads. Older versions of SciQLop read the number as `True`.
- When the window stops responding for more than 3 seconds, SciQLop now writes what it was doing to a file in its `diagnostics` folder. The setting (Settings › Application › Profiling) was on by default but only worked in debug mode.
- The first plot of an out-of-process virtual product no longer blocks the window while its process starts (up to 15 seconds before, on a busy computer). If that process stops, its plots now say so instead of showing as busy for ever, and a line has its name in the legend before its first data. Starting one such process no longer removes the results that another one is handing over.
- Open plots follow their virtual product. Defining it again, with `create_virtual_product` or by re-running a `%%vp` cell, updates them at once, with its new labels and inputs; the inputs' values are kept. Before, they kept running the old function unless a `%%vp` cell changed nothing but the function's body. When the new version is drawn another way, or the product is removed, the plot says so and keeps its data, instead of showing "Internal C++ object already deleted". Products that run in another process still need to be plotted again.
- Changing an input declared with `Depends(...)` and re-running the `%%vp` cell now uses the new input. The product silently kept the old one until SciQLop restarted. The same went for the type of `start` and `stop`.
- The test call of a `%%vp` cell (`--debug`, or no return annotation) passes `start` and `stop` in the type the function asks for, as plots do. A function written for `datetime` or `np.datetime64` got plain numbers there, and failed only in the cell.
- A virtual product that returns a calculation on Speasy variables shows the label it declares on its axis. Before, it showed the calculation (`divide(multiply(norm(imf…`) with the unit of its first input, e.g. nT for a speed.
- An out-of-process virtual product no longer waits on the network for its first data. The worker loaded Speasy to check the result's type, and loading Speasy pings each data server; with one down, the first request hung for up to 30 seconds.
- A product that fails to load now says why on its plot. Before, the error only went to the log, and the plot just stayed empty. This covers virtual products and data products alike, for example an archive that can't be reached.
- Several virtual-product mistakes used to give an empty plot with no message. They are now errors shown on the plot:
  - returning something other than a tuple, a `SpeasyVariable` or `None`, such as a DataFrame or a bare array;
  - returning data entirely outside the requested time range, usually because the times are not seconds since 1970 (milliseconds, for example);
  - returning `Colored(...)` without `colored=True`, or the reverse.
- A virtual product may return a list instead of a tuple.
- Out-of-process virtual products (`out_of_process=True`) now report the same mistakes on their plot. Before, their errors and colour mismatches only went to the log, and data outside the requested range drew nothing without a word.
- `debug=True` now checks each result against the declared product type and labels. A vector with 2 columns instead of 3, or a misshaped spectrogram, is now reported. Its errors show on the plot instead of only in the log. It also no longer breaks on callbacks that take `datetime` arguments.
- In a `%%vp --debug` cell, a number knob without both a `min` and a `max` is now a number box. Before, it was a slider from -10¹⁸ to 10¹⁸, so any drag jumped to an absurd value.

### Plugins

- New plugin contract: a plugin defines `activate(ctx)` and adds what it provides through extension points with `ctx.contribute(...)`. `load(main_window)` still works.
- `plugin.json` can list `dependencies` and `optional_dependencies` on other plugins, with version ranges. Plugins load in dependency order, and the plugin list shows why one did not load.
- Plugins can add data providers, product and plot kinds, drop rules, panel kinds and panel extensions, commands, menu entries, shortcuts, export formats, Properties panel sections, magics, settings pages, docks, workspace sections, agent backends, tools and skills, quickstart shortcuts, guided tours, smart-search domains, catalog providers, panel template file formats, time-range presets and themes.
- A plugin whose `activate` fails is removed with everything it added; the other plugins keep running. Disabling a plugin takes effect at the next restart.
- **Provisional:** `activate(ctx)`, the extension points and their contribution classes may still change in the next minor release. Plugins using them should pin SciQLop below the next minor version. Kind ids saved in templates and workspaces stay stable.
- The time-range bar offers "1M" (30 days), and the command palette's "Set time range" offers every duration the bar has.
- "Set time range" in the command palette takes any typed duration: a number and a unit (m, h, d, w, M for 30 days, y), such as "2d", "90m" or "1w". Text it cannot read leaves the range unchanged and says so in the status bar. Before, anything other than 1h, 1d, 1w and 1M silently became one day.
- `%install` now loads a new plugin right away, like the plugin store does. Before, you had to restart SciQLop. Only an upgrade of a plugin that is already loaded still asks for a restart. `install_packages()` and the agents' install tool behave the same way.
- `%install gh:owner/repo@tag` installs a package straight from GitHub. A GitHub URL works too. The package name is taken from the repo name.
- `%install name @ git+https://...` works without quotes. Before, the spaces split it into three separate arguments.
- `%restart` restarts SciQLop into the same workspace, like the Restart button in the settings. `%install` now points at it when an upgraded package needs a restart.
- A workspace's dependency list kept every version of a wheel ever added (sciqlop_cocat 0.1.0 … 0.7.0 at once), and asked uv to install them all. Adding a newer wheel, by path or URL, now replaces the older one, as `%install` already did. Wheel URLs and bare git URLs are also told apart by their package, not counted as one package named "https" or "git".
- Plugins can declare command-line tools in `plugin.json` (`"tools"`). SciQLop installs each one with uv, in its own environment inside the workspace's `.tools` folder, when it is first needed, so a tool whose dependencies clash with SciQLop's (Mistral Vibe) still runs. An agent backend whose tool is missing offers to install it, and to update it when its plugin needs a newer version. Tools can be Python packages (installed with uv) or npm packages (with npm, for Node.js CLIs like opencode). "Remove unused workspace tools" in the command palette removes those no plugin uses anymore. Exported workspaces leave `.tools` out.

### Catalogs

- Closing SciQLop after working with big catalogs no longer takes minutes or hours. SciQLop followed each event with its own small callback, and PySide re-reads all of them each time one event is destroyed: 40 000 events took 16 s to destroy, and four times longer each time the count doubled. One shared callback does the same work; 40 000 events now take 0.03 s.
- The event table's time columns are titled "Start (UTC)" and "Stop (UTC)" and show milliseconds when an event has some, so two burst events in the same second can be told apart. An unlabelled event's menu title ends with "UTC".
- "Zoom to event" on an event with no duration shows one hour on each side, like Jump mode. It used to set an empty range.
- The event menu's "Show in catalog browser" is now "Show in Catalogs", the name of the pane.
- An event's attributes are edited from the panel only in Edit mode, like moving or deleting it. In View and Jump mode the menu entry reads "Show attributes…" and the window only shows them.
- Right-click a catalog event on a plot: the panel menu starts with that event. Edit attributes… opens a small editor next to the plot, which edits like the catalog browser's event table (read-only where the table is); Show in catalog browser, Zoom to event, Copy start and stop (UTC, two spreadsheet cells), and Delete (in edit mode, when the catalog allows it). Plugins' event menu entries show there too. With the current plotting library this needs the crosshair on (the default), to know which event is under the mouse.
- Catalog providers can give a tooltip on every row of the catalog tree (`node_tooltip(node_type, path=None, catalog=None)`), not only on their own row, and on their context-menu actions (`ProviderAction(..., tooltip=...)`).
- A provider's `status_changed` now repaints its project and folder rows too, so badges and "(read-only)" labels update right away.
- A provider can say its permissions changed (`capabilities_changed.emit(catalog)`, or `None` for all of its catalogs): open event tables, plot overlays and the tree follow without closing anything or losing the selection.
- A provider can send information that is not an error (`notice.emit("...")`); it shows in the status bar but isn't reported as a failure.
- Quitting SciQLop while a catalog operation was still running (opening the catalog database at startup, a save) made it crash on exit. It now waits for that operation to finish.
- A local catalog operation that failed in the background was never reported, and it blocked catalog refreshes until restart. It only showed up later, as a "Timeout loading events" message. The failure now shows right away, and the catalogs keep refreshing.

### Virtual products

- `%%vp --path` now names the product. Before, a product was tracked by its function name. A second cell with the same function name silently replaced the first product's code, whatever `--path` said. This happened most often with two notebooks sharing one kernel.
- A new virtual product appeared in the product tree before it was fully set up. Code reacting to the new entry could find it without its function or its column names. It now appears only once it is ready.

### Agents

- Several conversations can work at once. Opening another session, starting a new one, or switching to another agent no longer interrupts an answer in progress. That conversation finishes in the background, marked ⏳ in the session list, and clicking it shows it again. Before, opening another session while an answer streamed hid the answer and could send your next message to the wrong session. An approval or a question from a conversation you are not looking at says which agent asks and that it is in the background. On an agent without a session list (Albert, Copilot), an answer moved off screen could never be shown again, so New session in the middle of one asks to stop it first.
- With no assistant installed, the Agents panel says so in plain words and offers "Open the Plugin Store". It showed a red error.
- An assistant that fails to start can be retried with a "Try again" button, and one that needs a tool keeps an "Install…" button after you decline the offer. The message no longer starts with the error's class name.
- The permission modes are "Read-only", "Ask before changes" and "Auto-approve" (they were "No writes", "Confirm writes" and "Yolo"). The approval question says what the assistant wants to do and shows code as code.
- An agent plugin that failed to start, for example Albert without an API key, made every agent plugin loaded after it fail too. Now the chat panel shows the error, and you can pick another agent from the list.
- In the chat, `$...$` inside an indented code block was rendered as math. It now stays code, like in fenced code blocks.
- While an answer streamed in, the chat rebuilt its thinking parts on every update, even when they hadn't changed. It now rebuilds only the parts that changed.
- Every SciQLop start added an empty "New session" to the session list of ACP agents such as opencode. SciQLop opens a throwaway session to read the model list, and it opened it in the workspace. Agents that can delete sessions (opencode 2) now get that session deleted right away; it opens in the workspace, so the model list includes providers from the workspace's agent config. Agents that can't (opencode 1) get it opened in a separate folder, which keeps it out of the list.
- "Delete session…" now works for ACP agents that can delete sessions, such as opencode 2.
- Typing `/` in the chat now completes opencode's commands and skills, as it does for Claude. They used to never appear: opencode only announces them once a session exists, and the chat asked only when it opened. The list comes from the session SciQLop opens at startup to read the models, and it is refreshed after every answer.

### Dependencies

- SciQLopPlots 0.49.0 (from 0.47.1), with Qt and PySide6 6.11.2 and PySide6-QtAds 5.1.1. A line plotted from one column can now be coloured by a third variable and shows a colour scale, like multi-column lines (SciQLopPlots#113). Plots of plain arrays, colour maps and waterfalls now fit their data when first shown. N-D projection plots can be saved as PNG, JPG, BMP or PDF.

## v0.14.2 — 2026-12-22

Fixes only, taken from the next version (0.15).

### Installing and workspaces

- SciQLop works with uv 0.14, which removed an option SciQLop passed to it: creating a workspace, and installing or removing a plugin, failed at once. Older uv versions still work.
- `sciqlop` installed with pip starts without activating its venv first: it finds the uv installed beside it.
- A workspace that lists a package as a path to a wheel file starts again.
- Adding a newer wheel of a package to a workspace replaces the older one, and two packages given by URL are both kept.
- "Restart now", opening another workspace and the store's restart now ask about unsaved catalog changes, like closing the window does. They used to quit directly and the edits were lost.

### Catalogs

- Quitting SciQLop while a catalog operation was still running (opening the catalog database at startup, a save) made it crash on exit. It now waits for that operation to finish.
- SciQLop could crash a moment after the "Events without a catalog" dialog was closed while a deletion was still running.
- A local catalog operation that failed in the background was never reported, and it blocked catalog refreshes until restart. The failure now shows right away, and the catalogs keep refreshing.

### Agent chat

- The opencode, Kimi and Antigravity chats start again. They install agent-client-protocol, whose version 1.0 removed a module SciQLop used. Versions 0.12 to 1.x now work.
- An agent that fails to start no longer stops the other agent plugins from loading.

### Plotting

- Projection plots draw again for `panel.plot_data(t, xyz, plot_type=PlotType.Projection)` and for products with more than three components, such as an MMS position with its magnitude. They gave three empty panes with no error.
- A panel template saved as YAML can be loaded again, including the files written by earlier versions.
- Moving the mouse over a plot no longer closes SciQLop when a text item sits far outside the view, for example at a time with no data (#151).
- `TimeRange(start, stop)` accepts `np.datetime64` of any unit. Before, units coarser than nanoseconds raised `TypeError`, and nanoseconds were read as seconds, which put the range billions of years away (#150).
- Renaming a panel in Properties renames its tab, and `plot_panel()` finds it by its new name.
- Closing a panel no longer crashes SciQLop while it shows a spectrogram computed in another process (an out-of-process virtual product) that is still being drawn.
- A `%%vp` cell no longer fails with "Internal C++ object (ProductsModel) already deleted".

### macOS

- A crash in a web page (welcome page, Plugin Store, agent chat) no longer closes SciQLop: web pages now run in their own process, as on Linux and Windows.
- On recent macOS versions, SciQLop could crash when the mouse cursor changed to the wait or move cursor. That was a bug in Qt 6.11.1.

### Dependencies

- SciQLopPlots 0.50.1 (from 0.47.1), with Qt and PySide6 6.11.2 and PySide6-QtAds 5.1.1. A line plotted from one column can now be coloured by a third variable and shows a colour scale, like multi-column lines (SciQLopPlots#113). Plots of plain arrays, colour maps and waterfalls now fit their data when first shown. N-D projection plots can be saved as PNG, JPG, BMP or PDF.

## v0.14.1 — 2026-10-06

### Virtual products

- `%%vp --debug` now prints a report in the cell output, not only on the debug panel: each input with its shape, unit, columns, NaN share, value range and time span, then the same for the result, then the checks. When the function fails, the report shows the error and its traceback. Before, a failing function printed nothing in the cell.
- Tracebacks of a failing virtual product show your own code again. The line in your function that raised was hidden whenever SciQLop's code called it, which is always. In a development checkout, frames from installed libraries such as speasy were hidden too.

### Catalogs

- Saving right after adding events now keeps them in their catalog. The Save was committed before the step that puts a new event in its catalog, so after a restart the catalog came back empty and the events sat in "Orphan events". This hit the catalog browser's Save too when pressed right after an import, and could also lose the folder of a catalog created just before saving.
- `catalogs.persist(path)` writes a catalog to disk from a notebook or an agent, like the catalog browser's Save. Writing events from Python only changed them in memory, and nothing in Python could save them.
- `panel.catalog_mode` reads and sets a panel's catalog mode (`"view"`, `"jump"` or `"edit"`), like the mode combo and Ctrl+Shift+M.
- Reading or changing a catalog from a cell right after startup waits for its events to load. `catalogs.get()` returned an empty catalog while they were still loading, and `add_events` or `save` then worked from that empty list, so the catalog showed only the new events.
- The event editor accepts ratings from 1 to 10, the range the catalog store uses. It stopped at 5, so editing an event rated higher by another tool lowered its rating to 5.

### Agent chat

- Agents are told to ask before acting when a request leaves open a choice that changes the result: the product, the time range, the frame, the exact definition of a quantity, or what to deliver. At most three questions, each with the answer they would pick, so a "yes" is enough. Clear requests go ahead without questions.
- Agents get skills, published into each workspace's `.claude/skills/` folder, where opencode and Claude Code find them: settling what the user wants before a larger task, finding the right data product, designing and testing virtual products, labeling events in catalogs, troubleshooting empty or slow plots, and writing SciQLop plugins. They load only when a task needs them, so they don't lengthen every session. Agents that don't load skills are pointed at the files from `AGENTS.md`.
- `sciqlop_set_time_range` accepts ISO-8601 times as well as epoch seconds, like `sciqlop_fetch` and `sciqlop_describe_product`. It failed with "could not convert string to float" on the ISO times agents pass to the other tools.
- The `AGENTS.md` guidance tells agents how to try a virtual product's maths before writing it: load the inputs with `sciqlop_fetch` from their product-tree paths, compute on them, then run the product once with `--debug`. An agent asked for |V_alpha − V_p| spent about ten tool calls hunting Speasy identifiers instead.

### JupyterLab

- The JupyterLab panel no longer stays blank white until you reload it. If the page fails to load, or loads without Lab starting, it is loaded again on its own (jupyqt 0.6.6). This happened mostly on a busy start, such as the first one after an update.

## v0.14.0 — 2026-10-05

### Python version

- SciQLop now needs Python 3.13 or 3.14; 3.11 and 3.12 are no longer supported. The installers bring their own Python, so this only matters if you install SciQLop with pip.

### Settings and shortcuts

- Settings hide expert options by default, so the panel is less daunting: diagnostics, autoscale percentiles, plugin folders, agent-chat tuning and similar knobs appear once you tick **Show advanced settings** at the bottom of the category list. SciQLop remembers the choice. A plugin marks a setting as advanced with `json_schema_extra={"advanced": True}`, or a whole settings class with `advanced = True`.
- Every keyboard shortcut can now be changed in **Settings › Keyboard Shortcuts**: click a shortcut, press the new keys, or clear it to disable the shortcut. Changes apply right away, menus and tooltips included, and a warning marks two actions sharing a key. Plugins add their own with `SciQLop.components.shortcuts.register_shortcut`.
- **Help › Keyboard shortcuts** (**F1**) lists every shortcut, searchable. It also shows up in the command palette.
- The command palette and profiling shortcuts moved to the new page. A key you had changed for them there is back to its default (Ctrl+K, Ctrl+Alt+P/S/O).

### Tutorials

- Every notebook cell now imports what it uses, so a section runs on its own after the cells that set up its panel or data. Before, 54 cells across 11 notebooks relied on imports from earlier sections. A test keeps it that way.
- The bundled tutorials were checked against the current API and brought up to date. Examples that failed or misbehaved are fixed: panel names in the magics tutorial (`Panel0`, not `"Panel 1"`), a catalogs tutorial that failed on a second run, a DSP spectrogram that dropped everything after the first data gap, and a |B| envelope that misaligned after a gap.
- Text that no longer matched SciQLop is corrected, such as mouse-wheel controls, plot item lifetime, workspace folders per OS, and inspector section names.
- New material where it fits: timeline plots, coloured and `Depends(...)` virtual products, the cursor knob and `scope`, `background_subtract`, catalog overlays from Python, the extra line and span items, log-binned histograms, and the keyboard shortcuts, command palette and guided tour.

### Linux AppImage

- The AppImage no longer needs `libfuse2`. It now embeds the static AppImage runtime, so it starts on systems that only ship fuse3, such as recent Fedora, and on Ubuntu 22.04+ without installing `libfuse2`. It still needs the `fusermount3` (or `fusermount`) tool, which desktop installs ship. Where FUSE is unavailable altogether (containers, some clusters), run it with `--appimage-extract-and-run`.

### Plugin Store

- The welcome page's **Featured** pane is now **Featured plugins**: it lists only plugins, each with its picture from the Plugin Store (or a coloured tile with its initial when it has none), instead of the same generic icon for every entry.
- The welcome page says when installed plugins have updates, listing each with its installed and new version. **Review updates** opens the Plugin Store on its Updates page. The banner goes away once they are updated.
- The **Updates** page has an **Update all** button. It updates every listed item one after another, so one that fails to install does not stop the others, then offers a single restart. Failures are listed with their error, and the button stays for another try.

### Agent chat

- A web transcript renderer (Settings → Agent chat → Transcript renderer) draws the chat transcript with highlighted code, LaTeX math and native collapsible tool steps. It is the default for new configurations; an existing configuration keeps its saved choice, so switch it there to try it.
- A bare `<word>` in a chat message (for instance `sciqlop_api_reference('<module>')` outside backticks) no longer swallows the rest of the message: the transcript renders markdown with raw HTML disabled.
- The transcript no longer jumps around: expanding or collapsing a tool node, changing the activity verbosity, or new agent output while you had scrolled back all kept teleporting the view to the bottom (every update rebuilds the document and used to scroll to the end unconditionally). The view now follows new output only while you are at the bottom, keeps your place otherwise, and re-pins itself as the document's layout grows so streaming output can no longer strand it mid-way.
- Resuming a session no longer shows SciQLop's old persona preamble as your first message, nor uses it as the session's label: the preamble was glued onto the first prompt of every session until now, and the workspace `AGENTS.md` has carried that guidance since 0.12. New sessions send your words verbatim; old transcripts have the preamble stripped on replay.
- Agents can now inspect and rearrange a panel instead of guessing: `sciqlop_describe_panel` returns every subplot and graph with its index, and the gated `sciqlop_plot_product`, `sciqlop_remove_graph`, `sciqlop_remove_plot` and `sciqlop_move_plot` tools each return the resulting layout. The plotting workflow in the workspace `AGENTS.md` now goes through `sciqlop_plot_product` rather than hand-written `exec_python` code.
- The workspace `AGENTS.md` guidance now teaches the Speasy NumPy layer (do the maths on the `SpeasyVariable`, never on `.values`) and pushes the declarative virtual-product form (`Depends(...)` inputs, `Scalar[...]`-style return annotations, `%%vp`) as the only form to write. The `virtual_products` API reference carries the same example.
- The workspace `AGENTS.md` guidance now tells agents that `sciqlop_exec_python` runs on the kernel thread: go through `SciQLop.user_api`, never reach into raw SciQLopPlots/Qt objects, and never call Qt object methods generically. An agent looping over a graph component's methods called `deleteLater()` from the kernel thread and crashed SciQLop (#145).
- After a crash, the next start offers to let an agent investigate it. You pick the agent (Claude, OpenCode, …); the request lands in the agent panel unsent, so you can choose the model or edit it before sending. The agent reads the session log (with the Python stack of every thread) and, on macOS, the system crash report, works out what crashed, looks for an existing issue, and drafts a bug report. Once you agree, it opens the prefilled GitHub issue in your browser for you to submit. The report carries a diagnosis, not raw stack dumps, and your home path and user name are replaced before anything leaves the machine. Without an agent, the offer opens the log.

### Diagnostics

- Every launch now keeps its own log, `logs/sciqlop-<date>-<time>-<pid>.log` in SciQLop's data folder, and the 10 most recent are kept. `last-launch.log` was overwritten by the next launch, so the log of a crash was usually gone by the time anyone looked. Under the native launcher it was also garbled: two processes wrote it at once, and every line of SciQLop's output appeared twice.
- A crash now writes the Python stack of every thread into that log, not only in debug mode.
- Every line of the session log starts with its time, to the millisecond, so the last lines before a crash can be placed in time. Qt's own warnings carry their time zone and category too (#139).
- A crash is reported by its signal name, as in "SciQLop crashed (SIGSEGV, signal 11)", instead of a raw exit code that read differently in the dialog and the log (#139).
- The crash report the agent reads includes the last agent tool calls of the crashed session, with their arguments and times: the call still in flight is usually the trigger (#139).
- Debug mode (`SCIQLOP_DEBUG`) no longer fails to start on Windows.
- Profiling has keyboard shortcuts: **Ctrl+Alt+P** starts a trace straight away, to a dated file in SciQLop's `traces` folder, **Ctrl+Alt+S** stops it, and **Ctrl+Alt+O** opens the last trace in Perfetto (Cmd+Option on macOS). They work from floating panels too, and can be changed in Settings › Keyboard Shortcuts. Settings › Profiling sets the number of traces kept in that folder (10 by default; older ones are deleted when a trace is saved). **Tools › Profiling › Start trace to file…** still lets you pick the file.
- **Tools › Profiling › Show traces folder** opens that `traces` folder in your file browser.
- The launcher's error window has a **Restart SciQLop** button. After a crash it starts SciQLop again in the same workspace, where the crash-report offer is waiting.

### UI

- **M** (autoscale), **L** (log scale) and **H** (hide the selection) work again on plots that plugins show outside a plot panel, such as the CDF workbench preview and the MSA fit inspector. SciQLopPlots 0.36 stopped binding these keys itself, and SciQLop only bound them on panel plots. Every plot now gets them the first time it has keyboard focus.
- Plotting a product — by drag and drop, the product tree menu, the command palette or `panel.plot_product` from a notebook — on a panel whose time range lies wholly before or after the product's data (as its inventory states it) now says so over the panel, with the product's coverage and a **Go to first data** / **Go to last data** button that moves the panel there, keeping the window length — as the Speasy proxy's plot page does. The notice goes away as soon as the time range changes. Speasy products report their coverage through the new `DataProvider.coverage(node)`; other providers report none, so they get no notice.
- "Add attribute" in the catalog browser refuses the names of built-in event fields (`start`, `stop`, `author`, `uuid`, `tags`, `products`, `rating`). An attribute named `author` with no rows selected blanked the author of every event in the catalog.
- Adding a plugin folder or enabling a plugin in Settings now loads it right away, without a restart; its python dependencies are installed first, with the running stack pinned. Only removing a folder or disabling a plugin still asks for a restart, since running code can't be unloaded.
- Anything that only takes effect after a restart now offers a **Restart now** button: updating or uninstalling a plugin from the app store, changing the enabled plugins or the extra plugin folders in Settings, and pinning a new SciQLop version on the workspace you are running. SciQLop restarts into the same workspace. Updating a plugin no longer tries to load it a second time over the running version.
- Comboboxes that were populated after creation (agent model/effort/backend pickers) or never sized (attribute type, knob choices, activity and writes pickers) clipped their item text in the popup. `fit_combo_to_content` now re-fits whenever items change, and every combobox in the app uses it.

- Closing a plot panel whose data callback is still running (a slow or stalled network request, for instance) no longer freezes SciQLop until the call returns. This covers the tab's close button as well as `PlotPanel.close()`.
- Closing a floating plot panel no longer crashes SciQLop (segfault on macOS). Qt's `QRhiWidget` keeps a pointer to the graphics context of the window it leaves; closing a floating panel moved its plots out of the floating window, which was then destroyed before the plots. The plots are now destroyed first, whichever way the panel is closed.

- Settings that hold a size in bytes, such as the Speasy cache limit, are shown and edited as `20 GB` instead of `20000000000`. Input like `500MB`, `1.5 GB`, `2 TiB` or a plain number of bytes is accepted, and the value is saved when you press Enter or leave the field, not while you type.

- Spectrogram products that come without a Y axis (some AMDA datasets return only time and 2D values) now plot against the channel index instead of failing on every fetch with "not enough values to unpack". An empty time window shows an empty plot instead of that error. A virtual spectrogram may return `(x, values)` for the same result (#144).

### Catalogs

- A catalog shown on a panel can stop drawing its events: untick **Show spans** in its entry of the panel's **Catalogs** menu, or pass `show_spans=False` to `panel.add_catalog_overlay(...)`. It stays attached, so Jump mode still moves the panel to the event you pick. Useful for a catalog you only navigate with, like a list of flybys.
- The catalog mode picked in a panel's chrome row (or with Ctrl+Shift+M) now takes effect right away and shows in the right-click Mode menu. On a fresh panel it only changed the combo: the panel stayed in its previous mode, so Edit did not allow editing, until a catalog was added or the mode was set from the menu.
- Removing a catalog overlay from a notebook or agent cell no longer crashes SciQLop (#147). The cell reached the panel through its internal `_impl` and deleted the overlay's spans off the GUI thread, under a pending redraw. A user_api object's `_impl` is now a proxy outside the GUI thread, so any call made through it runs on the GUI thread. The kernel's `plugins` variable now hands out plugin objects the same way.

### Performance

- A Speasy fetch no longer holds a second copy of its time axis: the timestamps are turned into epoch seconds in place. On a 68-million-point fetch (a 1 kHz product over two days) that is 0.55 GB less held and 1.1 GB less at the peak, which matters on an 8 GB machine that was already swapping. Other providers keep their variables untouched, since a virtual product may return one it keeps.
- Plot panels stay more responsive while data loads. The panel used to watch every event of every plot from Python just to catch right-clicks, so each repaint and mouse move waited for the data-loading threads. It now only runs Python on an actual right-click.
- Right-clicking a plot opens the panel menu again. The change above relied on right-clicks bubbling up from the plot to the panel, but the plot's drawing widget stops mouse events from propagating, so the menu only opened outside the plots. The drawing widget now asks for the menu itself, still without watching every event.
- The highlight that blinks the start-time field on a new panel, and the zoom-limit field when you zoom past the limit, is now animated by Qt itself instead of restyling the field from Python on every frame.
- Dragging a plot updates the time-range bar at most ten times a second instead of on every frame; the bar still shows the final range as soon as you stop.
- Speasy products, and virtual products declared `cachable=True`, now fetch half a view extra on each side. Panning or zooming within that range no longer fetches or re-bins anything. Other virtual products keep exact fetches, since they may return a fixed number of points for any range.
- Opening a template no longer fetches a wrong time window first. Raising the template's zoom limit made every new graph fetch the panel's previous range before the template's own range was set.

### Workspaces

- Updating a workspace's SciQLop no longer waits for the next start, or rewrites a running workspace. Each workspace now has two environments, like an immutable OS or an Android update. The new version is installed into the spare one while SciQLop keeps running, and the next start switches to it in a moment. A failed update leaves the working environment untouched. The spare environment costs almost no disk: uv shares files with its cache (about 2 MB of its own on btrfs). Existing workspaces keep their `.venv` as the first environment; the second is `.venv-b`. Plugin updates and removals from the Plugin Store, including **Update all**, go to the spare environment the same way and apply on restart; a newly installed plugin still loads right away.
- When SciQLop fails to start, the launcher's error window has a **Reset environment** button (next launcher release). It rebuilds the workspace's Python environment on the newest SciQLop release and restarts; notebooks, settings and the workspace itself are kept. A workspace that follows `main` stays on `main`. The old environment is renamed aside first (`.venv.reset-<date>`), so a file Windows refuses to delete never blocks the rebuild; what can't be deleted is retried on later starts and never ends up in workspace copies or archives. `sciqlop --reset-environment` does the same from the command line.
- A workspace whose pinned SciQLop can no longer be installed now starts on the newer release you are running, and keeps it as its new pin. A workspace created by 0.13.0 failed on every launch, even after installing 0.13.1, because its pin still asked for 0.13.0 and that version's dependencies no longer installed. It could only be fixed by wiping the workspace. This only happens when nothing is installed to fall back to: it never moves a workspace to an older or development version, or overrides a version you chose explicitly.
- Changes to the running workspace's settings made from the welcome page (a pinned SciQLop version, an example's dependencies, an installed example) are no longer undone by the next `%install` or rename in the same session: those wrote back the copy loaded at startup. Every change now re-reads the workspace file first, and changes made at the same time no longer overwrite each other.
- `%install` and app-store installs and uninstalls go into the running SciQLop's environment even after a notebook calls `os.chdir()`; they used to fail with "No virtual environment found".
- Adding an example's dependencies to the running workspace keeps the running stack pinned, like `%install` and the app store.
- Duplicating or exporting a workspace keeps a `pyproject.toml` inside a sub-folder (your own package); only the generated one at the workspace root is left out.
- Notebooks now remember what they were written with. Every save records the SciQLop version and the workspace's packages, with their installed versions, in the notebook metadata (`metadata.sciqlop`). Local packages and plugin folders are left out. Opening a notebook that needs packages this workspace lacks, or a newer SciQLop, offers to install them here or to create a new workspace that matches the notebook.
- `%install` no longer risks upgrading the Qt stack, SciQLopPlots or numpy under the running SciQLop: it installs with the running versions pinned, like the app store already did.
- Each workspace card on the welcome page shows the SciQLop version it runs (`0.13.0`, `main`, or, when the workspace has no pin, the version installed in it: an unpinned workspace follows the launcher, which is not always the SciQLop showing the page). A pinned release older than the newest one on PyPI is shown in orange; hover it for the version to update to.
- Choosing "main (development)" as a workspace's SciQLop version now installs from `main`. It used to reinstall the version SciQLop itself was running (0.13.0 on a released install), because the choice was saved as an empty version, which means "same as SciQLop". It is now saved as `main`; workspaces with no version keep following SciQLop.

### Dependencies

- SciQLopPlots 0.47.1 (from 0.42.2). Autoscale leaves a 5% margin on value axes, so a 0/1 flag line keeps its labels; change it with `axis.set_autoscale_margin(f)` or in the axis inspector (time and colour axes are never padded). The crosshair tooltip shows times in UTC, like the axis, and names the hovered timeline interval (0.47.1). Timelines can stack overlapping intervals and forbid overlaps (0.47). Interval timelines are drawn like a logic analyzer's wave view (0.45), with 22 px lanes that grow with a taller plot and an inspector entry with their settings (0.46). A timeline added above another plot no longer collapses to zero height. Log axes spanning about a decade or less, such as a spectrogram's frequency axis, now get readable ticks at round values (1, 2, 5 × 10ⁿ) instead of crowded evenly spaced ones. A time cursor now draws one line across every plot of the panel, using SciQLopPlots' new `MultiPlotsVerticalLine` (SciQLopPlots#124). Selecting an event in the catalog browser now really selects its span on the plot; that step did nothing since SciQLopPlots 0.20. The release also brings interval timelines (0.43) and fixes for panning, log axes and restyled lines.
- jupyqt is now `>=0.6.5`, for the notebook save and open hooks behind the notebook stamp.
- speasy is now `speasy[blosc]>=1.8.4`: data from the Speasy proxy can arrive Blosc-compressed (byte-shuffle + zstd per array), decoded with `numcodecs`. This also moves the cache backend to pysciqlop-cache 0.2.2.

- speasy is now `speasy[blosc]>=1.8.5`, which brings pysciqlop-cache 0.3 and pycdfpp 0.15. The cache now stores arrays out of band, so loading cached data no longer copies it while holding the GIL.
- Bumped SciQLopPlots 0.39.1 → 0.40.0. Graphs can fetch a margin around the view (`set_prefetch_margin`), row-major and float32 data (what Speasy returns) take the fast resampling path, and axis and tick labels are cached instead of laid out on every replot.
- Bumped SciQLopPlots 0.42.0 → 0.42.1: adds Windows ARM64 wheels.
- Bumped SciQLopPlots 0.42.1 → 0.42.2: plot items, axes and panels can no longer be changed from another thread. A setter called off the GUI thread runs on it a moment later, and creating an item there raises `RuntimeError` instead of crashing (#147).
- Bumped SciQLopPlots 0.41.0 → 0.42.0. Zooming into a burst of dense line data (a 1 kHz product, or many samples per timestamp) no longer draws every raw point in view on each frame: the resampler used to count its coarse bins, not the points, to decide the view was sparse. Speasy products now prefetch within a 256 MB budget, so zooming out on a dense product no longer fetches twice the view. The plot's own drawing and resampling steps now show in SciQLop traces.
- Bumped SciQLopPlots 0.40.0 → 0.41.0: one abi3 wheel per platform, text tick labels at fixed values, `set_gap_threshold` on line graphs, and a destroyed graph component is no longer referenced.
- Bumped SciQLopPlots 0.39.0 → 0.39.1: zoomed-out spectrograms on a log colour scale no longer look a decade too bright.
- Bumped SciQLopPlots 0.37.0 → 0.39.0. It brings seven new colour gradients (Viridis, Cividis, Magma, Inferno, Plasma, Turbo, Coolwarm; Jet stays the default), colour-by-scalar for line graphs and curves, and a remote graph that no longer stays greyed out after an error or an empty answer. Its enums are now plain `IntEnum`s, so `list(ColorGradient)` shows every gradient; a coloured graph no longer resets the plot's gradient to Jet.
- Bumped SciQLopPlots 0.36.1 → 0.37.0. Curves and projection graphs can be coloured by a scalar with a real colour scale (`z_axis()`: pinned or automatic range, log scale, gradient, NaN gaps); a coloured curve now draws a colour bar, and `plot.set_curve_color_scale_enabled(False)` restores the old look. Projection plots emit `time_marker_changed`, projection graphs expose their components and visibility and can share one legend, and `set_plot_stretch` sets the relative height of the plots in a panel. `ProductsModel.remove_node` removes a product or folder from the tree.
- SciQLopPlots 0.37.0 also fixes two problems reported here: destroying a graph no longer waits for a data callback that is still running (the freeze when closing a panel, #137), and adding a product from another thread is applied on the model thread (#138). SciQLop's workaround for #138 stays in place; the one for #137 (delaying a closed panel's destruction) is gone, since that delay is what let a floating panel outlive its window.

### User API

- `create_virtual_product` reads labels from the callback's return annotation, so `-> Scalar["|B|^2"]` needs no `labels=`. Explicit `labels=` still wins. Before, the docstring's own example raised `ValueError`.
- `display_name=` now works for every virtual product type. Before, only spectrograms used it.
- Out-of-process virtual products can call `speasy.get_data` again. The worker process never set up Speasy's providers, so every such fetch failed with "Can't find a provider" and the plot stayed empty.
- Plot items accept CSS colours such as `"rgba(200, 50, 50, 0.3)"`: lines, spans, text, ellipses, curves, waterfall lines and timeline categories. Before, these colours were invalid and the item drew nothing. A colour string that can't be read now raises `ValueError` instead.
- `HorizontalLine` has `visible`, like the other plot items. Its default colour follows the theme, like `VerticalLine`; it was black.
- `plot_data(..., plot_type=PlotType.XY, graph_type=GraphType.Scatter)` draws a scatter. Before, XY and projection plots always drew a curve. Without `graph_type`, they still draw a curve.
- `create_plot_panel(name="...")` names the new panel. `list_plot_panels()` returns the names of the open panels.
- `GraphType`, `GraphLineStyle`, `BinStrategy`, `AxisType`, `CoordinateSystem` and `Orientation` can be imported from `SciQLop.user_api.plot`.
- Docstrings now match the code. Histograms take bin counts only, with `Linear` or `Log` spacing (`SymLog` and explicit edges raise `NotImplementedError`). DSP functions take a `SpeasyVariable`; arrays go through `dsp.arrays`. Gap-aware filters add one NaN sample per gap. The fluent example ends with `.panel`. The panel templates tooltip says a template keeps the time range.
- Interval timelines (experimental): `plot, tl = panel.add_timeline()` adds a plot of named lanes (lane height follows SciQLopPlots' default unless you pass `lane_height=`), and `time_series_plot.add_timeline()` adds a strip over existing data. `tl.set_intervals(start, stop, lane=, category=, label=, ids=)` takes epoch seconds, `datetime64`, datetimes or date strings, and ids of any hashable type. `tl.on_hover`, `on_selection`, `on_edit`, `on_create` and `on_delete` report back with your ids; `on_edit` gets every interval of one drag together. Edits are proposals: the timeline keeps your data until you call `set_intervals` again. Overlapping intervals of one lane can stack into sub-rows: `tl.stack = "category"` gives each category a fixed, named sub-row in `tl.category_order` (or `"time"` packs them as needed); `tl.forbid_overlap = True` stops drags at the neighbouring block of the same row; `tl.snap_to` also takes a list of times (datetimes, date strings, `datetime64` or epoch seconds) to snap edges to. `tl.style` is `"wave"` (bus-shaped bars, an idle line per lane, labels centred in the visible part of a bar; the default) or `"bars"`. `plot.legend_visible` hides a plot's legend. The plot-panel tutorial has a new section.
- Virtual products and layers can take a time cursor: `t: Annotated[float, Knob(widget="vline")] = 0.5` puts a draggable vertical line on the plot and passes its time (epoch seconds) to the callback. A default between 0 and 1 is a fraction of the visible range, so the line starts in view and follows pans and zooms; dragging it keeps its place in the view. Any other default is an absolute time and stays put. By default the line shows on every plot of the panel; `scope="plot"` keeps it on the product's own plot.
- Time spans and cursors take `Knob(scope="panel" | "plot")`. A span has been drawn on every plot of the panel since April (`"panel"`, still the default); `scope="plot"` keeps it on the product's own plot. The cursor takes the same option. The MVA tutorial now has a cell that plots the raw field and the MVA output together, so the span shows on both.
- Timeline-style plots (on/off lanes, instrument modes) no longer need workarounds (#146). `plot_data(...)` and `plot.plot(...)` take `line_shape=LineShape.StepLeft` (or `StepRight`, `StepCenter`) for steps, and `gap_threshold=0` so a line graph never breaks at a long flat stretch. Both are also `Graph` properties. `plot.set_axis_tick_labels("y", {0: "MAG", -1: "SWA"})` shows names instead of numbers on an axis; `None` restores the numbers. `LineShape` is separate from `GraphLineStyle`, which keeps meaning the dash pattern.
- Plugins can add their own submenu to the plot panel's right-click menu with `SciQLop.user_api.plot.register_panel_menu(title, entries)`: `entries(panel)` returns `(label, callback)` pairs each time the menu opens. `unregister_panel_menu(title)` removes it.
- A histogram driven by a callback, `panel.histogram2d(callback)`, now loads as soon as it is created. Before, it stayed empty until the panel's time range changed. Panning or zooming the histogram's own plot no longer calls the callback with that plot's x values as the time range.
- An out-of-process virtual product dragged from the products tree now really runs out of process. Before, a dropped path didn't match the product's registration, so its callback ran inside SciQLop. Plotting from Python was not affected. Paths written with `//`, or with a `/` inside a name, match too.
- Out-of-process virtual products now get their provider's plot hints, such as log scales and axis labels. Before, a remote spectrogram always showed linear y and colour axes, even when its provider's `plot_hints(node)` asked for log.
- A late empty or error answer from an out-of-process virtual product no longer marks the newer request as done while it is still running.
- A virtual product can colour its line, or its projection curve, by a scalar: return `Colored(data, color=c)` with one colour value per sample, and declare it with `create_virtual_product(..., colored=True, color_label="|B| (nT)", color_gradient="thermal")`, or annotate `-> Colored[Vector["X", "Y", "Z"]]` in a `%%vp` cell. The colour uses the plot's colour scale, works out of process too, and is sorted along with unsorted data.
- Every colour gradient can now be given by name (`"jet"`, `"thermal"`, `"grayscale"`, ...). Only `Candy`, `Cold`, `Hot` and `Polar` were recognised before, because the names were read with `dir()`, which lists only some members of that enum.
- `%%vp` now reads return annotations written under `from __future__ import annotations`. They were strings, so they were ignored: the type was guessed from the data and the labels were lost.
- `%workspace add-example` printed the result's dict keys (`name, is_update, missing_dependencies`) as the missing packages, and suggested installing them. It now lists the real missing dependencies and says "Updated" when the example was already installed.
- `PlotPanel.move_plot(from_index, to_index)` reorders subplots; `plot.graphs` lists a plot's plottables in draw order; every plottable wrapper exposes `name`.
- The "+" new-panel button no longer appears in the title bar of auto-hide side panels (Products, Catalogs, Settings, Properties, Chat).

## v0.13.1 — 2026-10-01

### Dependencies

- model2vec is now `>=0.8`. Since huggingface_hub 2.0, which recent tokenizers reject, a workspace sync fell back to model2vec 0.2.4, and with it tokenizers 0.13.3, transformers and torch. tokenizers 0.13.3 has no Python 3.14 wheels, so creating or updating a workspace failed with "can't find Rust compiler".

## v0.13.0 — 2026-09-14

### Agent chat

- Fixed markdown rendering breaking while an agent streams its answer (headings, lists and code fences fusing into the previous paragraph), while the same session re-opened later rendered fine. Backends that emit complete per-message texts (Claude — one message per API round between tool calls) had those texts glued together with no separator before rendering; stream blocks now carry a `complete` flag so self-contained markdown units stay separate (token-streaming backends keep merging deltas). Each unit also no longer inherits the previous block's paragraph format (the role label's `h4` used to leak onto the first paragraph, and streamed `## headings` lost their heading level).
- The transcript now shows the model's thinking (dim italic text above the answer, like Claude Code), both live and when resuming a previous session. A new `ThinkingBlock` is part of the agent backend contract; the Claude backend previously dropped thinking blocks entirely because it only extracted `.text` from SDK content blocks.

### User API hardening (fuzzing campaign 2026-06-12)

- Fixed all graphic primitives (`Text`, `Ellipse`, `CurvedLine`, `Pixmap`, `HorizontalLine`, `add_hline`) failing with a cryptic `NameError` on plots obtained through `panel.plots` enumeration: those wrappers held a `SciQLopPlotInterfacePtr` smart pointer that the C++ item constructors reject. Plot wrappers now dereference the pointer to the concrete plot at construction, so every public path yields identical objects.
- `plot_product` with an unknown or invalid product now raises a clear `ValueError` (including the `//`-joined path and a hint that paths use Products-panel display names) instead of an internal `TypeError: cannot unpack non-iterable NoneType`.
- `TimeSeriesPlot`/`XYPlot`/`ProjectionPlot` gained a real `plot_type` property (the protocol stub silently returned `None`); on destroyed plots it raises the same "does not exist anymore" `ValueError` as other plot methods.
- A `plot_function` callback that raises now shows the error on the plot's in-canvas overlay (Error level, cleared on the next successful fetch) instead of only printing a console traceback while the plot stayed empty forever.
- `panel.save(path)` now raises `OSError` when the underlying exporter fails (missing directory, no write permission) instead of silently writing nothing.
- `panel.time_range` rejects non-finite bounds (NaN corrupted the panel to 1970) and zero-width ranges (what `TimeRange('garbage', …)` silently parses to).
- Destroying a panel's inner widget directly no longer corrupts the dock layout for sibling panels: a dead panel's zombie dock entry is cleaned up automatically, and panel enumeration is robust against half-destroyed Shiboken wrappers (it used to raise and report zero panels while live panels still existed).
- Validation sweep: `histogram2d` rejects non-positive bins and >25M-cell grids; `plot_data` rejects missing `y`, scalar (0-d) arrays, and complex data (the imaginary part was silently dropped); `zoom_limit_seconds` rejects negative values; `plot_panel(name)` raises `TypeError` for non-string names; `remove_plot` documents its Python-style negative indexing.

Round 2 (`docs/api-fuzzing-report-round2-2026-06-12.md`):

- `catalogs.save`/`create`/`add_events` now reject events whose start is after their stop (mirroring tscat's rule; `start == stop` stays allowed). Such events used to be accepted into the user-api cache while the tscat store rejected them asynchronously on its driver thread — the two stores silently disagreed about catalog contents afterwards.
- `plot.remove_graph(graph)` now refuses to remove a graph that belongs to another plot (`ValueError`) — it used to destroy the other plot's graph — and raises `TypeError` on non-graph arguments instead of a raw `AttributeError`.
- `TimeRange` now parses date strings and datetimes on the Python side: unparseable strings raise `ValueError` instead of silently producing a NaN range (rendered as 1970), and timezone-aware datetimes are no longer shifted by the host timezone (the C++ overload interpreted them as local time).
- `create_virtual_product` validation: a non-enum `product_type` (e.g. the string `'Scalar'`) raises `TypeError` instead of silently returning `None`; empty or non-string paths are rejected; argument errors are reported in a sensible order (path, callback, type, labels) instead of everything being masked by the Scalar label message. The direct `VirtualScalar`/`VirtualVector`/`VirtualMultiComponent` constructors enforce the same label rules as `create_virtual_product`.
- `catalogs.get(None)` and friends raise `TypeError: catalog path must be a str` instead of a raw `AttributeError`; a non-dict event meta raises a clear `TypeError`; `panel.add_layer(..., scope='bogus')` raises `ValueError` listing the allowed scopes; the `catalogs` docstring examples use the real provider names (`My Catalogs`, `Remote`).
- Virtual product paths now accept a leading separator: `my//prod`, `//my//prod`, `/my//prod`, `my/prod` and `/my/prod` all resolve to the same product-tree path (a leading `/` used to be rejected as a side effect of the Round-2 validation); blank and hollow paths are still rejected.
- Plot items (`Text`, `Ellipse`, `CurvedLine`, `Pixmap`, …) support `item.visible` again — the `NotImplementedError` guard is gone now that SciQLopPlots implements `visible()` / `set_visible()` upstream.

### DSP (`SciQLop.user_api.dsp`)

- New `background_subtract(var, *, q=50.0, window=None, mode='diff', gap_factor=3.0)` — per-channel background removal for spectrograms, the standard first step for radio dynamic spectra (I-LOFAR, e-Callisto) and equally usable on energy spectrograms. It estimates a background per frequency channel *down the time axis*, then expresses each sample relative to it. `q` is the estimator's percentile (50 = median; 5–10 when bursts fill much of the window), `window` is `None` for one constant background over the whole window or an `int`/`timedelta`/`np.timedelta64` for a sliding one, and `mode` is `'diff'` (`S − bg`), `'ratio'` (`S / bg`) or `'db'` (`10·log10(S / bg)`). The output keeps the input's time and frequency axes and carries the right `UNITS` per mode; `ratio` and `db` yield NaN rather than ±inf where `S ≤ 0` or `bg ≤ 0`, so one bad sample can't destroy a colormap's colour scale. Also available as `dsp.arrays.background_subtract(x, y, ...)` for raw ndarrays.
- Backed by two new SciQLopPlots DSP kernels, `column_percentile` and gap-aware `rolling_percentile` — the first reductions in the module that run down the time axis per column rather than across columns within a row.

### Dependencies

- Bumped SciQLopPlots to 0.33.1 — a crash/UAF fix batch (products flat-model node pointers freed while still referenced, multigraph component wrappers going stale on column shrink, vertical spans surviving a direct plot destruction, empty-container `organize_plots`), plus correct rendering of C-order `(n, k)` 2-D curve buffers, double-precision FFT/spectrogram windows, sub-panel theme propagation and faster bulk product ingest.
- Bumped matplotlib to 3.11.1 and PySide6-QtAds to 5.0.0.2 (same PySide6 6.11.1 ABI).
- Bumped SciQLopPlots 0.33.1 → 0.36.1 and matplotlib 3.11.1 → 3.11.2; preinstalled `ipympl==0.10.0` so tutorial matplotlib cells render on the first session (previously the backend registered only after a restart).
- `jupyqt` now requires >= 0.6.3: earlier versions call IPython's `run_cell_async` without `transformed_cell`, a hard `TypeError` since IPython 9.16, which silently kills every notebook execute request (shipped as a fix in v0.12.2).
- Test/dev dependencies: `tscat >= 0.5.1` (what `tscat_gui` 0.7 resolves to anyway) and `mcp >= 1.19.0, < 2` — mcp < 1.19 has no branch for a `CallToolResult` returned by a low-level `call_tool` handler (the shape claude-agent-sdk's in-process server produces) and ships the pydantic model's `(field, value)` tuples as content, breaking every agent tool result; mcp 2.0 drops the low-level `Server` decorators the ACP tool server is built on.

### Bug fixes

- Fixed the embedded JupyterLab being unrecoverable after its own File menu's **Shut Down** or **Log Out**: reopening the panel — even from Quick start — kept showing the dead page. Shut Down tears down the whole jupyverse app, and Log Out navigates to a `/logout` route no jupyverse module serves; in both cases SciQLop only raised the existing dock instead of asking jupyqt for the widget again. It now re-requests it on every open, and jupyqt >= 0.6.4 relaunches a dead server and navigates back to Lab only when the view isn't already there (so a live session keeps its state).
- Fixed SciQLop aborting when kernel code touches a widget it reached through `sciqlop_app()`. Notebook cells and agent tools both run on the jupyqt kernel thread, so `sciqlop_app().topLevelWidgets()[0].resize(...)` was a direct cross-thread Qt call — it walked the layout into the WebEngine dock and died in `QQuickWidget::createFramebufferObject`, whose GL context is main-thread affine. `sciqlop_app()` now returns the real application on the GUI thread and a `MainThreadProxy` of it anywhere else; the proxy marshals every call, attribute read and assignment to the GUI thread, wraps QObjects returned inside lists/tuples/sets/dicts (how a raw widget usually escapes), and leaves signals connectable. `sciqlop_exec_python`'s description now states that cells run off the GUI thread and that widgets must be reached through `user_api` or the namespace's `main_window`/`app`.

- Fixed the embedded JupyterLab breaking after package updates (white screen with `ChunkLoadError`, or most Lab plugins failing with settings-API 500s). Workspace venvs used to install both the real `jupyterlab` package and `jupyterlab-js` (pulled via jupyqt → jupyverse) — two distributions shipping the exact same `share/jupyter/lab` data files. Removing or upgrading either one (a `%install`, a plugin change, a SciQLop upgrade re-resolving the venv) deleted the shared files out from under the survivor and left orphan empty directories that crashed the Lab settings endpoint. Workspace venvs now install only `jupyterlab-js` (single owner of the data files), and `prepare_workspace` runs a self-heal after every sync that detects gutted `jupyterlab-js` data files (reinstalls them) and prunes orphan empty directories — so venvs already damaged in the field recover automatically on the next launch.

- A dev (`.dev`) build's workspace venv now installs SciQLop straight from the `main` branch instead of an unpinned `sciqlop[all]`, which silently resolved the latest *released* version from PyPI. This let a pre-release installer test run exercise stale code without any indication it wasn't testing the build under test.

### Windows installer

- SciQLop now installs **per-user without administrator rights**. Both the offline and online Inno Setup installers set `PrivilegesRequired=lowest`, so there is no UAC prompt and the install lands in `%LOCALAPPDATA%\Programs\SciQLop` (Start Menu / Desktop shortcuts follow the per-user locations automatically). A migration step detects a leftover system-wide install from an earlier release and offers to remove it with a single UAC prompt; declining (or lacking admin) does not block the per-user install.

### HTTP proxy support

- SciQLop now works behind an HTTP proxy. A new **Settings › Application › Network** entry (`proxy_url`, `no_proxy`) is injected into the environment before workspace preparation, so the bundled `uv`, speasy data downloads, `requests`/`httpx` clients, and the Jupyter server all route through the proxy — fixing the launcher hanging at "Preparing workspace…" when started from a desktop shortcut (which inherits no shell environment). The same value is applied as Qt's application proxy (`QNetworkProxy.setApplicationProxy`) for in-process Qt networking and Qt WebEngine. An explicit in-app setting overrides the environment; when empty, any inherited `HTTP(S)_PROXY` is honored. The online installer also gained a proxy wizard page so its Python/uv/Node downloads can reach the network at install time.

### Welcome page

- Creating a workspace now asks for a name and confirms before restarting into it; blank names are rejected in the backend. The workspace picker no longer guesses the newest entry after creation.
- "View in Store" on a plugin's details pane now opens that plugin's own store page instead of the store front.
- The Updates banner lists the 0.13 highlights.
## v0.12.1 — 2026-08-05

### Bug fixes

- Fixed JupyterLab failing in **newly created** workspaces with "A connection to the Jupyter server could not be established" while workspaces created around the 0.12.0 release kept working. The generated workspace `pyproject.toml` only pinned nine host packages, so a fresh `uv sync` re-resolved the whole embedded Jupyter stack from PyPI. IPython 9.16 turned `run_cell_async(transformed_cell=None)` into a hard `TypeError` (deprecated since 7.17), and jupyqt calls it exactly that way — the first execute killed the `jupyverse.kernels` module during prepare, tearing down the fps application and dropping the frontend's connection. `ipython` is now pinned to the host version, along with every installed `fps-*` / `jupyverse-*` distribution: jupyqt is already pinned to the host, so the release train it drives has to be pinned with it instead of being re-resolved package by package. Existing broken workspaces heal themselves on the next launch — the new constraint block changes `pyproject.toml`, which invalidates the stale `uv.lock` and forces a fresh resolution.

## v0.12.0 — 2026-05-17

### Bug fixes

- Fixed SciQLop aborting startup with an error dialog when the workspace dependency sync cannot reach the network (closes #115). `prepare_workspace` now treats a `uv sync` failure as a recoverable warning when the workspace venv exists, so users can still launch offline (e.g. on a plane) and use bundled features such as the CDF plugin and local files. A real venv breakage (no `python` executable) still propagates as before.
- Fixed two SIGSEGV crash classes during plot/panel teardown caused by Shiboken wrappers calling methods on half-destructed C++ objects (`QWidget::sharedPainter` segfault). `LayerRenderer.dispose` and `_DataSpan.cleanup` now cache the relevant axis/panel signals at connect time and disconnect against the cached reference instead of reaching back through `self._plot.x_axis()` / `self._panel.time_range_changed` from a `destroyed` slot. The rule is documented in `docs/qt-lifetime-patterns.md` for plugin and layer authors.
- Fixed the time-range bar's zoom-limit setter snapping to "Unlimited" whenever the requested value didn't exactly match a preset (so a plugin pushing `max_range_seconds=7200` silently disabled the clamp). Non-preset values now snap up to the smallest preset `>= value` and only fall through to "Unlimited" when no preset fits.
- Fixed the macOS main window opening at the default ~640×480 (≈¼ of a Retina screen). `setGeometry()` from `__init__` is unreliable before the native NSWindow exists — initial geometry is now applied from the first `showEvent` so it actually takes effect across Linux, Windows, *and* macOS.
- Fixed the crosshair toggle button on macOS rendering its icon larger than the button bezel. Switched the toggle from `QPushButton` to `QToolButton` (Qt's intended widget for icon-only toggles) so `iconSize` is respected exactly on every platform.
- Fixed callback knob introspection failing under Python 3.14 lazy annotations when the callback was decorated with `functools.wraps`: annotation lookup now goes through `inspect.unwrap` + `inspect.get_annotations` so wrapper chains stay transparent.
- Fixed `Pydantic` swallowing `ConfigEntry` subclasses' `category` / `subcategory` class attributes as model fields when annotated with `str`; `ConfigEntry.__pydantic_init_subclass__` now rejects that shape early with a clear error message so the misconfiguration cannot reach runtime silently.
- Fixed `yaml.SafeDumper` choking on `pathlib.Path` values inside `ConfigEntry` fields; SciQLop registers a multi-representer so any `Path` subclass round-trips through the settings YAML.
- Fixed the command palette `plot.product` action failing on products whose name contains a `/` (e.g. AMDA's `final / prelim`). Snippet generation already uses `//` as the tree separator; the command palette path now follows the same convention so product names round-trip losslessly.
- Fixed `Tools › Agent Chat` opening multiple entries (one per registered backend) and failing to raise an already-docked Agent Chat tab. The menu now publishes a single entry that focuses (and shows) the wrapping `CDockWidget` regardless of which backend is currently active.
- Fixed catalog-level actions appearing on providers/catalogs that don't support them — actions are now gated on the catalog's `Capability` bitmask so providers can publish only the operations they actually implement.
- Fixed several silent failures in the `user_api` plot wrappers (`x_axis`/`y_axis`/`color_scale` accessors raising opaque `RuntimeError`s after the underlying `SciQLopPlot` was deleted); calls now go through `_get_impl_or_raise` so callers see a clear "the plot does not exist anymore" message.

### macOS polish

- Refreshed the startup splash with the current SciQLop dashboard screenshot and moved the phase + detail text into a solid dark bar at the bottom of the splash. The previous semi-transparent overlays were unreadable against bright colormap regions in the new image. Detail lines collapse when empty so the bar shrinks to a single phase row when there's nothing to report.
- macOS bundles now derive their `Info.plist` `CFBundleShortVersionString` and `CFBundleVersion` from `pyproject.toml`, so the version reported by Finder / `mdls` matches the installed SciQLop.
- The running SciQLop no longer shows as "Python" in the menu bar, Dock and Cmd+Tab switcher. macOS names a process after the bundle owning the executable it runs, and the GUI is a bare interpreter spawned by the launcher; it is now started through a small `SciQLop.app` written into the workspace (a symlink to the real interpreter plus an `Info.plist`), using CPython's `__PYVENV_LAUNCHER__` hook so the workspace venv and `sys.executable` are unchanged.

### Per-panel crosshair toggle

- New per-panel chrome button that toggles the crosshair + hover tooltip on every plot in the panel at once. Catalog interaction is now a separate explicit mode that disables crosshair while it's active so the two gestures (click-to-select-event vs. crosshair value readout) no longer fight each other. State is per-panel — new plots inherit the panel's current toggle.

### Speasy integration

- Speasy SSC products now publish their `coordinate_system` parameter as a runtime `ChoiceKnob`, so users can switch between GSE / GSM / SM / GEI / GEO / MAG without re-issuing the plot.
- Each Speasy `ConfigSection` is now exposed as a SciQLop `ConfigEntry` subclass: fields, types, defaults, and descriptions are read from Speasy at import time and rendered in the Settings UI through the existing delegate registry. Loading and saving go through Speasy's config rather than a parallel YAML file, so the Settings UI now controls Speasy's runtime configuration directly (proxy URL, cache retention, preferred CDA access method, ...).

### Graphic primitives (`SciQLop.user_api.plot`)

- `Pixmap`, `Ellipse`, `Text`, and `CurvedLine` gained keyword-only styling args (`line_color` / `line_width` / `line_style`, `fill_color`, `color`, `font_size` / `font_family`, `start_termination` / `stop_termination`, `start_direction` / `stop_direction`). Defaults now follow the plot's palette `WindowText` so primitives stay legible on both light and dark themes — passing `color=` / `line_color=` overrides explicitly.
- `Pixmap` accepts an existing `QPixmap` in addition to a path or raw bytes.
- `CurvedLine` seeds its Bezier control handles along the straight start→stop segment by default; the previous default of `(0, 0)` made the curve sweep toward 1970 on a time axis. `start_direction` / `stop_direction` kwargs still let callers add curvature.
- Re-exports for `SciQLopPlotRange` (from `SciQLop.user_api.knobs`) and `Pixmap` / `Text` / `CurvedLine` / `LineTermination` (from `SciQLop.user_api.plot`) so notebook users no longer have to reach into `SciQLopPlots`.

### Windows packaging

- Fixed SciQLop's install silently failing on Windows when the source repository path contained spaces.
- Embedded a DPI-awareness manifest in the launcher so the Windows installer renders correctly on HiDPI displays; the MSIX bundle no longer ships the multi-hundred-MB test-data archives.
- Honored `SCIQLOP_DIST_DIR` to override the hardcoded `D:\dist` location used by the Windows build pipeline.

### Documentation

- Rewrote the bundled tutorial suite. Dropped the parallel `solutions/` tree, folded the standalone fluent-API tutorial into the basic plot panel chapter (tutorial 8 removed), reordered chapters, and added consistent "What you'll learn" / "Prerequisites" / "Next step" headers plus a shared glossary. `example.json` now declares `ipympl` so matplotlib cells render interactively in the embedded JupyterLab.
- Display-oriented tutorial matplotlib cells now end with `plt.show()` (save-only helpers excepted).

### Catalogs

- Removed the standalone "Open Catalogue Explorer" toolbar action shipped by the tscat plugin. The embedded TSCatGUI window duplicated functionality already covered (and surpassed) by SciQLop's native catalog browser, and was misleading for users who expected the two surfaces to stay in sync. The dedicated TSCatGUI window is still reachable on demand via right-click on the *My Catalogs* row in the catalog browser → "Open in TSCat editor…", routed through the existing `CatalogProvider.actions()` extension point so any provider can publish its own backend-specific UI the same way.
- Drag & drop events between catalogs. Default = link (event appears in both catalogs, single UUID; tscat's many-to-many is honored). Hold **Shift** to move (remove from source). Hold **Ctrl** to duplicate (new UUID, independent copy). Cross-provider drops always duplicate. Implemented via a new `EVENT_LIST_MIME_TYPE`, a `CatalogProvider.handle_event_drop(target_catalog, events, action, source_catalog)` hook, and a dispatcher in the catalog tree that derives the action from the keyboard modifiers held during the drop.
- Drag & drop catalogs within the catalog browser tree (cross-provider copy + same-provider move). Cocat catalogs can be moved within the same room via a CRDT attribute mutation (`MOVE_CATALOG`); cross-room moves still need a cocat library primitive and remain unsupported.
- Drag & drop a catalog from the browser onto a plot panel adds it as an overlay — same gesture as drag-from-tree, no menu round-trip.
- Surfaced tscat orphan events (events with no catalogue membership) as a virtual *🗑 Orphan events* row under *My Catalogs*. The row is delete-only (no rename, no color-by); dragging an orphan onto a real catalog gives it a parent and the orphan query stops listing it. The row appears/disappears live as orphan presence changes. Plus a right-click "Clean up orphan events…" action on the provider that opens a focused cleanup dialog (check-and-delete + "Delete all"). Implementation routes everything through the tscat-gui driver: a `GetOrphanEventsAction` runs the `tscat.get_events()` / `tscat.get_catalogues()` query on the driver QThread (never on the main thread, where it would race the SQLAlchemy session and silently break catalog loading), the provider caches the result, and `catalogs()` reads only the cached boolean — so the catalog hot path stays O(1) and works correctly even with tens of thousands of orphan events.
- New `CatalogProvider.attribute_spec` API for typed metadata schemas: providers can publish per-attribute types and constraints (rating, author, tags) that the event table delegate honors. Tscat and cocat ship default attribute_specs for `rating`/`author`/`tags`. User-added attribute schemas are persisted via catalog attributes (cocat-syncable) with a precedence chain (catalog override → provider default).
- New chip-style tag list editor for `list[str]` metadata columns; integrates with the existing `EventTableDelegate`.
- Cell display uses scientific notation for very small / very large floats (`< 1e-3` or `>= 1e6`) so wide floating-point values no longer break column auto-fit. Column auto-fit also samples a bounded number of rows instead of measuring every cell.
- Centralized default `attribute_spec` (rating/author/tags) on `CatalogProvider` so providers no longer redeclare them; browser/edit polish includes natural editing behavior on selected cells and a `+ Attribute` dialog with explicit type selection.

### Snippet generation refactor (Jinja2 templates)

- "Copy Python code" snippets (Speasy notebook + reproducer, VP reproducer, panel/plot reproducers) are now rendered from Jinja2 templates under `SciQLop/core/snippets/templates/` instead of inline string concatenation. Public surface: `SciQLop.core.snippets.render_snippet` and `SciQLop.core.snippets.format_product_path`.
- Generated snippets emit the double-slash-joined product path (`"speasy//amda//ACE//b_gsm"`) instead of a Python list literal, and drop the implicit `"root"` prefix. `//` is required because product names can contain `/` (e.g. AMDA's `"final / prelim"`); `to_product_path` prefers `//` when present so the round-trip stays lossless. `ProductsModel::node` strips a leading `"root"` — purely a producer-side cleanup.

### Editable event metadata in the catalog browser

- Made the event table the primary surface for inspecting *and* editing per-event metadata. Cells become editable when the provider declares `Capability.EDIT_EVENTS`; tscat and cocat write through to their respective backends (tscat via `SetAttributeAction`, cocat via CRDT `set_attributes`). Speasy events stay read-only.
- Type-aware editor widgets reused from the settings delegate registry: `bool`/`int`/`float`/`str` columns get the matching `SettingDelegate`; `start`/`stop` get a `QDateTimeEdit`. Column types are inferred from current values and cached.
- Multi-row selection with bulk-edit propagation: edit one cell with N rows selected and the value is applied to every selected row in the same column via `provider.set_events_meta`. Bulk delete removes every selected event in one operation. Re-entry guard prevents propagation from re-triggering itself.
- "Columns" toolbar button (and right-click on the table header) opens a popover with a search box, a checkable + drag-reorderable list of columns, and Show all / Hide all / Reset actions. Frozen columns (`start`, `stop`) are listed but cannot be hidden.
- Per-catalog column visibility and order persisted in a new `EventTableViewState` `ConfigEntry` keyed by `catalog.uuid`, written to user settings (YAML). Pure UI concern — does not sync via cocat CRDT.
- "+ Attribute" toolbar button prompts for a new metadata key and applies it (with empty value) to the selected events, or to every event if no selection is active. New keys auto-extend the table via `event_meta_changed` + `beginInsertColumns` (selection and scroll position survive).
- Backend additions on `CatalogProvider`: new `event_meta_changed = Signal(catalog, event, key)`, plus `set_event_meta`, `remove_event_meta`, `set_events_meta` (default delegates to `set_event_meta` so subclass overrides apply transparently). `CatalogEvent` gains `meta_changed = Signal(str)` and `set_meta` / `remove_meta` methods. Closes backlog items #21 (multi-selection + bulk edit) and #22 (event metadata display/edition).

### Knobs (parameterized data products)

- Added runtime-tunable parameters to virtual products and speasy templated parameters. Python VP callbacks can declare `Annotated[T, Knob(...)]` kwargs; speasy-templated parameters auto-expose their `ArgumentIndex` choices. Spec: `docs/superpowers/specs/2026-04-18-parameterized-virtual-products-design.md`.
- Public API surface: `SciQLop.user_api.knobs` (`Knob`, `KnobSpec`, `IntKnob`, `FloatKnob`, `BoolKnob`, `ChoiceKnob`, `StringKnob`, `validate_dict`, `canonical_hash`, `defaults_for`). Providers pass knob values through the existing `plot_product` callback; re-fetch is signal-driven.
- Inspector "Parameters" section with per-knob delegates (debounced or manual-apply) and a reset-to-defaults action in the panel context menu.
- `%%vp --debug` preserves knob values across re-plots by snapshotting `GraphKnobState` entries before clearing and restoring them after, so the user's tuning survives cell re-evaluation. When a Jupyter widget comm is attached, the magic also emits a best-effort `ipywidgets` strip bound bidirectionally to the graph state.
- Beyond scalar/choice knobs, added widget-bound variants: `TimeRangeKnob` renders as a panel-wide vertical span anchored to the view (the fractional default is re-resolved when the time axis changes), `ThresholdKnob` renders as a draggable horizontal line, and `DatetimeKnob` provides a datetime editor reused as a catalog attribute type.

### Annotation layers

- New annotation-layer system: a callable can be registered as a *layer* that receives data and returns a list of `Marker(time, value)`, `Span(start, stop)` or `HLine(value)` annotations to draw on a plot. Public types live in `SciQLop.user_api.layers` (`Marker`, `Span`, `HLine`, `register_layer`, `LayerProvider`).
- Three entry points: `@register_layer("path/in/tree")` decorator (auto-registers in the product tree as a `LayerProvider`), the `%%layer` cell magic that wraps the cell body into a registered layer, and the fluent `panel.layer(layer_callable, source=graph_or_product)` / `panel.add_layer(...)` API on `PlotPanel`. Layers can also be drag-and-dropped from the product tree onto a plot; the existing `ProductDnDCallback` routes them to the renderer.
- Runtime layer registry with hot-reload: re-evaluating a `%%layer` cell (or re-importing a module that uses `@register_layer`) replaces the layer in place without leaving stale entries in the product tree.
- Layer callbacks are typed by their data container: `Marker[float]`, `Span[float]`, `HLine[float]` accept either raw `SpeasyVariable` slices, plain ndarrays, or knob-tunable inputs (`Annotated[T, Knob(...)]` works inside layers too). The renderer infers the annotation type from the return value at first call and stays scope-aware so layers attached at the panel level vs. the graph level render in the right axes.
- Bug fixes shipped alongside: orphaned span widgets are now removed when a layer is deleted, scatter markers honor color overrides, the inspector reads the layer's user-visible name correctly, and speasy-attached layers re-fetch their data when their knobs change.

### Graph context metadata + "Copy Python code"

- Every plotted graph now carries a `GraphContext` envelope (Pydantic) capturing how it was produced: provider id, product path, knob values, callback identity, and a hash of the inputs. The envelope is attached on `_post_plot` for speasy/VP graphs, on `plot_static_data` and `plot_function` for the static/functional paths, and re-attached on knob changes via the `update_knobs` slot. Public surface lives in `SciQLop.core.graph_context` (schema, `attach_context`, `context_of`, `rich_of`, `provider_for`).
- Right-click menu on any plot now offers "Copy Python code" entries for each graph, generated by the graph's provider via the new `DataProvider.python_snippets(ctx, graph=None) -> dict[label, snippet]` and `extended_metadata(ctx) -> dict` hooks. Speasy graphs ship two snippet variants: *Reproduce in SciQLop* (`panel.plot_product(<path>, ...)`) and *Notebook (matplotlib)* (`import speasy as spz; v.plot(ax=ax)`). Virtual products ship a three-tier *Reproduce in SciQLop* snippet: importable callbacks expand to `from x import y` calls, lambdas/closures fall back to a comment stub, and unknown sources omit the entry.
- Hover tooltip on each plot summarizes the graph context (product, knob values, last fetch shape/dtype). Inspector tree rows gain a "Graph context" extension with the same fields plus a copyable code snippet panel; both update live when the time axis pans/zooms via `graph.parent().time_axis().range()`.

### Plot API extensions (`SciQLop.user_api`)

- New `Histogram2D` plottable + `panel.histogram2d(x, y, ...)` shortcut on `PlotPanel`, plus `histogram2d()` methods on `XYPlot` and `TimeSeriesPlot`. Routed through `to_plottable` so the standard `panel.plot(...)` dispatch picks it up automatically.
- New `Overlay` wrapper class (`SciQLop.user_api.plot.Overlay`) exposing the C++ overlay surface as a Pythonic property on every plot: `plot.overlay = Overlay(text=..., level=Level.Plot, position=Position.TopLeft, size_mode=SizeMode.Auto)`. Overlay enums (`Level`, `SizeMode`, `Position`) and the `Overlay` class are re-exported from `SciQLop.user_api.plot`.
- New `dsp` facade (`SciQLop.user_api.dsp`) wrapping 13 SciQLopPlots DSP primitives with `SpeasyVariable` round-trip semantics: `filtfilt`, `sosfiltfilt`, `fir_filter`, `iir_sos`, `interpolate_nan`, `rolling_mean`, `rolling_std`, `resample`, `fft`, `spectrogram`, `reduce`, `reduce_axes`, `split_segments`. A typed `dsp._arrays` pass-through layer is exposed for callers that need ndarray semantics directly. Three new tutorial notebooks cover overlay, histogram2D, and DSP usage.

### Runtime tracing & Perfetto profiling

- New runtime tracer accessible from **Tools › Profiling**: start/stop a Chrome-trace JSON capture, open it in https://ui.perfetto.dev/ via the "Open trace in Perfetto" entry. The trace is served from localhost and never leaves the machine — Perfetto runs entirely client-side. Capture can also be started before the GUI by setting the `SCIQLOP_TRACE` environment variable.
- Wrapped tracer module `SciQLop.core.tracing` (re-exported as `SciQLop.user_api.tracing`) over the upstream `SciQLopPlots.tracing` C++ surface, with auto thread naming (Python thread name → Qt `objectName()` fallback → synthetic `worker-N`) and a `traced(...)` decorator that handles `async def` callables and selective parameter capture. Falls back to no-ops when SciQLopPlots ships without the tracing submodule.
- Zones instrumented in the data path: `plot.replot`, `plot.replot.dispatch`, `provider._get_data`, `provider.get_data`, `provider.post_process`, `speasy.get_data`, `speasy.fill_nan`, plus `set_data` conversion vs. C++ submission split.
- Speasy internals are now traced via runtime monkey-patches (no speasy fork required): `speasy.cache.{with_cache, fetch_fragment_group, wait_pending}`, `speasy.cache.unversioned.{with_cache, split_fragments}`, `speasy.proxy.{is_up, version, get_product, get_inventory}`, `speasy.http.urlopen`, `speasy.file.{open, fetch_remote, list}`, `speasy.cdf.{read, load_variable, load_variables}`, `speasy.archive.get_product`, and `speasy.cda.{dl_variable, direct_archive}`. Each zone carries the matched product / URL / dataset as Perfetto args, splitting the formerly opaque `speasy.get_data` bar into a per-layer flame graph (cache vs. proxy vs. HTTP vs. CDF parse).

### Startup performance

- Splash window now paints almost immediately after launch instead of waiting for workspace resolution. The launcher used to import `SciQLop.components.workspaces.backend.settings` *before* showing the splash, which transitively pulled in `SciQLop.core`, `speasy.core`, matplotlib, scipy and IPython through an eager re-export chain in `workspaces/__init__.py`. The launcher now defers `resolve_workspace_dir` until after `window.show()`, and the `workspaces` package re-exports its public names lazily via PEP 562 `__getattr__`. The leaf settings import drops from ~3 s to ~140 ms (Linux warm cache) and importing the launcher loads zero heavy modules — the splash paints before any settings/speasy work runs (closes #119).

### AppStore

- AppStore now filters plugin entries by SciQLop version: each version's PEP 440 `sciqlop` specifier is matched against the running `SciQLop.__version__`. Incompatible versions disappear from the per-plugin version list, and a plugin with no compatible version is dropped from the listing entirely. Missing or malformed specifiers stay permissive so a broken metadata entry does not silently hide a plugin.

### Plotting & providers

- `PlotHints` are now provider-driven and aggregate across multiple products: when a plot panel hosts graphs from several providers, hints are merged via `provider.plot_hints(node)` per-graph rather than read once from the panel. Speasy graphs gain `SpeasyVariable.attrs` as ISTP fallback when the inventory metadata is sparse — labels and units now fall back to the variable's own attributes if the dataset metadata doesn't supply them.
- `_plot_items` now returns a `dispose` handle, and product callbacks have been factored to share a common base (Scalar/Vector vs. Spectrogram dispatch lives in one place).

### Cleanups

- Dropped the `experimental_collaboration` plugin (superseded by `cocat_catalogs`); the historical wiring inside the launcher and main window is removed.
- Various small cleanups across loader, settings, workspaces, core, and `user_api`. The `KnobBadge` overlay and one-shot discoverability hint were attempted then reverted in favor of the inspector "Parameters" section.

### Dependencies

- PySide6 / shiboken6 6.11.0
- PySide6-QtAds 4.5.0.3
- SciQLopPlots 0.24.0 (was 0.21.0 in v0.11.4)

## [v0.11.4](https://github.com/SciQlop/SciQLop/tree/v0.11.4) (2026-04-14)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.11.3...v0.11.4)

### Bug fixes (collaborative catalogs)

- Fixed remote CRDT updates (catalog create/delete/rename, event add/remove, event range edits) not propagating to the UI until the user left and rejoined the room. The cocat provider now subscribes to `DB.on_create_catalogue` and to each catalogue's `on_delete`/`on_change_name`/`on_add_events`/`on_remove_events` callbacks on join, and wires every wrapped event to `Event.on_change_range`. Local writes reorder wrapper state updates before the cocat call so the synchronous echo callbacks are idempotent no-ops.
- Fixed `CocatCatalogProvider` credentials not loading on macOS. The system keyring backend on macOS does not override `get_credential`, so the base-class lookup for `username=None` always returned `None` and stored passwords were unreachable on reload. The username is now persisted to YAML alongside the server URL and the password is fetched via `get_password(service, username)`. Existing Linux users with ≤0.11.3 YAML files (which never stored the username) fall back to `get_credential(service, None)` — supported by SecretService and Windows backends — and the username is written back to YAML on the next save, so no credentials are lost across the upgrade.

### Bug fixes (Windows MSIX)

- Fixed Windows Store certification failing on `v0.11.4.dev0` because `make_msix.ps1` concatenated `.0` onto the raw `pyproject.toml` version, producing `0.11.4.dev0.0` which violates the MSIX `{ushort}.{ushort}.{ushort}.{ushort}` format. The script now extracts the `major.minor.patch` prefix via regex and appends `.0` only to that.
- Fixed Windows Store certification "Sign returned error: 0x800700C1" on files with `.cat` extension. `astroquery.jplspec` and `astroquery.linelists` ship plain-text molecular-line catalog data files (`catdir.cat`, `partfunc.cat`) that the Store Sign preprocessor treats as Microsoft Authenticode Catalogs (PKCS#7) and fails to parse as ASN.1. Both subpackages are now stripped from the bundle — speasy only uses `astroquery.utils.tap.core.TapPlus`, so the removal is surgical. `bundle.ps1` also runs a local signtool preflight over every `.cat` in the staged bundle to catch this class of failure before submission.

## [v0.11.3](https://github.com/SciQlop/SciQLop/tree/v0.11.3) (2026-04-13)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.11.2...v0.11.3)

### Bug fixes (catalogs)

- Fixed panels keeping stale `CatalogOverlay` instances after a catalog is deleted. `PanelCatalogManager` now listens to `CatalogProvider.catalog_removed` for every existing provider and for any provider registered later (via `CatalogRegistry.provider_registered`), and drops the corresponding overlay automatically. Previously deleting a catalog via the tree, a collaborative backend, or the user API left every panel still drawing that catalog's events and broke UUID-keyed menu toggling.
- Fixed collaborative catalog sub-paths collapsing to the room root. Nested catalog paths beneath a cocat room are now encoded into the catalogue's `sciqlop_path` attribute and decoded on load, so nested catalogs survive round-trips. Room-membership lookups tolerate nested segments.
- Fixed catalog tree not showing `New Catalog.../New Folder...` placeholders on rooms joined after capabilities were granted. When a provider re-emits `folder_added` with new capabilities (cocat on room join), the tree model now walks into the inserted folder and installs the placeholders.
- Tightened `catalogs` user API path parsing: mixed separators and single-slash paths now raise `ValueError` with a clear message instead of being silently mangled. The public contract is now `//`-only, e.g. `"Shared//room//Cat"`.

### Bug fixes

- Fixed welcome page always showing "update available" because `SciQLop.__version__` was hardcoded to `0.11.0` in `SciQLop/__init__.py` and never bumped for 0.11.1/0.11.2. Version is now read from package metadata via `importlib.metadata.version("SciQLop")`, so it tracks `pyproject.toml` automatically.
- Welcome page update banner now uses `packaging.version` (PEP 440) for the comparison instead of a naïve numeric per-segment compare in JavaScript. Pre-release/dev versions (`0.12.0.dev0`) are now ordered correctly relative to final releases.

### Tooling

- Migrated version bumping from legacy `bumpversion` (in `setup.cfg`) to `bump-my-version` configured in `pyproject.toml`. Single source of truth (`pyproject.toml`), supports PEP 440 dev releases (`0.12.0.dev0` → `.dev1` → … → `0.12.0`). See `[tool.bumpversion]` in `pyproject.toml` for the workflow.

### Bug fixes (Windows MSIX)

- Fixed Windows Store certification "Sign returned error: 0x800700C1" by stripping non-amd64 PE binaries from the MSIX bundle. `pip._vendor.distlib` (`w32.exe`, `w64-arm.exe`, `t32.exe`, `t64-arm.exe`) and `debugpy._vendored.pydevd` (`inject_dll_x86.exe`, `attach_x86.dll`, `run_code_on_dllmain_x86.dll`) ship i386/arm64 launcher stubs that are valid PEs for the wrong architecture — the v0.11.1 MZ-magic check passed them through. The validator now parses the PE header (`e_lfanew` → `PE\0\0` → `IMAGE_FILE_MACHINE_AMD64`) and removes anything that is not a valid x64 PE.

## [v0.11.2](https://github.com/SciQlop/SciQLop/tree/v0.11.2) (2026-04-12)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.11.1...v0.11.2)

### Bug fixes (macOS bundle)

- Fixed bundled `python3` missing `LC_RPATH @executable_path/../lib`, which made `_lzma.so` (and other stdlib extensions linking against bundled dylibs via `@rpath`) fail to load at startup. Root cause was a bug in `make_bundle_portable.py` that passed basenames instead of full paths to the Mach-O detection helper, silently skipping every binary in `Resources/usr/local/bin/`.
- Fixed hardened-runtime library validation rejecting PySide6, shiboken6, numpy and other PyPI wheels loaded from the per-user workspace venv with `different Team IDs`. The bundled `python3` is now signed with `com.apple.security.cs.disable-library-validation`, `com.apple.security.cs.allow-dyld-environment-variables`, `com.apple.security.cs.allow-unsigned-executable-memory` and `com.apple.security.cs.allow-jit` (the last one fixes a V8 crash in `Chrome_InProcRendererThread` when the welcome page loads in QtWebEngine on Apple Silicon).
- Rewrote the macOS codesign pass to follow Apple TN2206 canonical inside-out signing: nested `.app` bundles deepest-first, loose Mach-Os outside `.app` and `.framework`, then each `*.framework/Versions/A` directory deepest-first (the canonical multi-version sign target — previously we were signing `Foo.framework` which left framework inner main binaries without secure timestamps), then the outer `SciQLop.app`. This fixes notarization rejection of `QtWebEngineCore.framework` (whose nested `Helpers/QtWebEngineProcess.app` made the previous re-seal pass corrupt the framework's main binary signature).
- The macOS `.app` is now notarized and stapled **before** being wrapped in the DMG, so the notarization ticket travels with the app into `/Applications`. Previously only the DMG was stapled, which made Gatekeeper fall back to an online ticket lookup on first launch and prompt "cannot verify".
- The CI bundle script now fails the build loudly if `notarytool` returns anything other than `status: Accepted` and dumps the `notarytool log` for the failing submission, instead of silently shipping unstapled or unnotarized DMGs.
- Pre-flight check verifies a `Developer ID Application:` certificate is in the keychain and matches `CODESIGN_IDENTITY` before starting the signing pass, failing fast on misconfigured CI secrets.

## [v0.11.1](https://github.com/SciQlop/SciQLop/tree/v0.11.1) (2026-04-12)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.11.0...v0.11.1)

### Bug fixes

- Fixed missing icons for remote catalogs (speasy cloud) and collaborative catalogs (link/link_off) in bundled builds — icon PNGs were referenced but never committed
- Fixed macOS codesign hanging in CI when the build keychain auto-relocked mid-build; switched to `apple-actions/import-codesign-certs` which keeps the keychain unlocked for the entire job
- Fixed flake8 F821 errors on `main` by gating forward-reference imports behind `TYPE_CHECKING` and bumping minimum Python to 3.11
- Fixed appstore picking the wrong plugin version when the version index is not sorted ascending — now uses `packaging.version.parse` max
- Fixed Windows Store MSIX pre-processing rejection (`0x800700C1`) by stripping non-PE artifacts (Unix shell scripts, `.a`/`.o`/`.so`/`.dylib`) from the bundle and validating every `.exe`/`.dll`/`.pyd` has the MZ magic bytes

## [v0.11.0](https://github.com/SciQlop/SciQLop/tree/v0.11.0) (2026-04-11)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.10.4...v0.11.0)

### New features

- **Catalog system rewrite**: New provider-based catalog architecture with capability-gated UI (create, rename, delete catalogs and events), tree/table split view browser, per-catalog color-coded overlays on plot panels, folder-based catalog paths, dirty tracking with deferred save, and jump-to-event navigation
- **Catalog browser improvements**: Context menu with New Catalog/New Folder, folder creation via placeholders, node type icons, placeholder type enum
- **Catalog user API**: Full CRUD API for catalogs from the Jupyter console — `catalogs.list()`, `catalogs.get()`, `catalogs.create()`, `catalogs.save()`, `catalogs.remove()`
- **Collaborative catalogs**: Real-time catalog co-editing via cocat (CRDT/WebSocket), ported to new provider API
- **Cocat multi-room provider**: Collaborative catalog provider now supports multiple rooms with on-demand joining and path-based catalog creation
- **Welcome page redesign**: Migrated to QWebEngineView + QWebChannel + Jinja2, two-column layout with hero workspace, news feed, featured packages, quickstart shortcuts, example browser with workspace picker modal
- **Welcome page workspace editing**: Workspace name and description editable from the details panel; package management with add/remove controls (installs immediately for active workspace, saves to manifest for inactive ones); resizable details panel; active workspace badge; latest GitHub release banner with update-available alert
- **App Store panel**: New dock panel for browsing community plugins with tab bar, search, tag filtering, sort, and detail panel (mock data, UI ready)
- **Workspace management overhaul**: Migrated workspace metadata from `workspace.json` (JSON) to `workspace.sciqlop` (TOML) with `WorkspaceManifest`, filesystem-based timestamps, auto-migration of old workspaces, auto-start JupyterLab for non-default workspaces
- **Workspace launcher**: Rewritten as workspace-aware supervisor process with venv isolation, plugin dependency resolution via uv, workspace switching (exit code 65), `.sciqlop`/`.sciqlop-archive` file associations, freedesktop MIME type and desktop entry
- **Product tree context menu**: Right-click on products in the tree to plot them ([\#70](https://github.com/SciQLop/SciQLop/issues/70))
- **Fluent plot panel API**: New declarative API for constructing plot panels from the Jupyter console (`user_api`)
- **Speasy plot backend**: SciQLop registers as a `speasy` plot backend — `speasy.plot()` renders directly into SciQLop panels
- **Speasy catalog integration**: Speasy inventory catalogs and timetables exposed as read-only catalog providers
- **Jupyter integration improvements**: Extracted `KernelManager` for kernel lifecycle, adaptive kernel poller, hardened subprocess cleanup with graceful termination escalation
- **Command palette**: Ctrl+K fuzzy command palette with QAction harvesting, multi-step argument chains, LRU history, and product plotting integration
- **Virtual product `%%vp` magic**: Cell magic for defining virtual products with type annotations (`Scalar`, `Vector["Bx","By","Bz"]`), `--debug` workbench mode with diagnostic overlays, hot-reload via `MutableCallback`
- **Settings system**: New Pydantic-based settings with category/subcategory organization, YAML persistence, and type-based UI delegate registry
- **Theming**: Dark palette support with automatic icon inversion based on current palette, styled QSplitter
- Per-event color mapping for catalog overlays: right-click a catalog → "Color by..." to color spans by a metadata column (categorical or continuous with matplotlib colormaps)

### Bug fixes

- Fixed non-deterministic catalog overlay colors — `hash()` replaced with `md5` for stable cross-process results
- Fixed `SignalRateLimiter` double-firing callback when both regular and max-delay timers expired
- Fixed missing `await` on `leave_room()` in collaborative catalog client
- Fixed sorted event list not re-sorted after drag-editing an event range
- Fixed `ConfigEntry` crash when loading an empty YAML file
- Fixed `ReadOnlySpecFile` asserting wrong variable on construction
- Fixed experimental collaboration plugin `self._ws` never assigned (WebSocket unreachable)
- Added `psutil` as declared dependency
- Fixed `logging.debug` call in `ExtraColumnsProxyModel` silently dropping arguments
- Fixed async plugin shutdown — cleanup now happens in `closeEvent` while event loop is alive, not in `aboutToQuit`
- Patched qasync to handle infinite timer delays (`anyio.sleep_forever()`)
- Fixed qasync exit code propagation — store on app instance since `exec()` doesn't return Qt's code
- Fixed workspace switching always landing on default workspace (double-import and env var issues)
- Fixed `list_existing_workspaces` default-dir comparison bug
- Fixed catalog event editing loop, table refresh, and double span creation
- Fixed catalog provider signal disconnection on unregister
- Fixed tscat datetime handling for naive/aware mismatches and ordering validation
- Fixed tscat catalog creation in folders and PySide6 enum deprecation warnings
- Fixed catalog `_folder_path` deduplication and parent expansion before inline edit
- Fixed lazy event loading for large catalogs (>=5000 events)
- Fixed JupyterLab file download support
- Fixed time range forwarding and label propagation in speasy plot backend
- Fixed `datetime64` conversion to epoch seconds in speasy backend
- Clear error message when speasy backend is used outside SciQLop

### Refactoring

- Reorganized codebase from layer-based to component-based structure (`core/` → `components/`)
- Moved workspace infrastructure and examples from `core/` to `components/workspaces/backend/`
- Moved plugin dependency resolution from `core/` to `components/plugins/`
- Removed dead code: old Qt widget welcome page subtree, `WorkspaceSpec`/`WorkspaceSpecFile`, unused core modules (`python.py`, `ExtraColumnsProxyModel.py`, `datetime_range.py`, `flow_layout.py`, `mpl_panel.py`, `time_span.py`), dead functions (`find_available_port`, `combine_colors`, `got_text` signal, 6 unused terminal message functions), simplified `from_json` API
- Renamed Jupyter `IPythonKernel/` to `kernel/`
- Modernized QSS theme to match welcome page design language
- Excluded speasy catalogs and timetables from the product tree (moved to catalog providers)

### Testing

- **Story-driven UI testing framework**: Declarative `@ui_action` decorator with narrative templates, `StoryRunner` for scripted tests and Hypothesis `RuleBasedStateMachine` for fuzzing — produces human-readable failure stories and pseudo-code reproducers
- Migrated plot and command palette workflow tests to story-driven API
- CI uploads fuzzer story artifacts on test failure

### Dependencies

- Bumped PySide6 to 6.10.2
- Added uv as a dependency
- Added hypothesis for stateful UI testing
- Frozen Jupyter packages for stability
- Added keyring for credential storage

## [v0.10.0](https://github.com/SciQlop/SciQLop/tree/v0.10.0) (2025-09-22)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.9.4...v0.10.0)

**Implemented enhancements:**

- Investigate if BriefCase can be a solution to distribute SciQLop [\#68](https://github.com/SciQLop/SciQLop/issues/68)

## [v0.9.4](https://github.com/SciQlop/SciQLop/tree/v0.9.4) (2025-06-03)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.9.3...v0.9.4)

**Implemented enhancements:**

- edit curve colors graphically from the inspector [\#41](https://github.com/SciQLop/SciQLop/issues/41)

**Closed issues:**

- Support older versions of numpy for PyHC environment inclusion? [\#67](https://github.com/SciQLop/SciQLop/issues/67)

## [v0.9.3](https://github.com/SciQlop/SciQLop/tree/v0.9.3) (2025-05-20)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.9.2...v0.9.3)

## [v0.9.2](https://github.com/SciQlop/SciQLop/tree/v0.9.2) (2025-05-15)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.9.1...v0.9.2)

## [v0.9.1](https://github.com/SciQlop/SciQLop/tree/v0.9.1) (2025-05-13)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.9.0...v0.9.1)

## [v0.9.0](https://github.com/SciQlop/SciQLop/tree/v0.9.0) (2025-05-09)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.8.1...v0.9.0)

**Fixed bugs:**

- Dev install and JupyterLab [\#64](https://github.com/SciQLop/SciQLop/issues/64)
- Time ax disappears when I delete the last plot [\#54](https://github.com/SciQLop/SciQLop/issues/54)
- AppImage terminal fork bomb [\#50](https://github.com/SciQLop/SciQLop/issues/50)
- plot list in inspector not synchronized with plot actually displayed  [\#36](https://github.com/SciQLop/SciQLop/issues/36)
- App crash [\#27](https://github.com/SciQLop/SciQLop/issues/27)

**Closed issues:**

- Error launching sciqlop [\#63](https://github.com/SciQLop/SciQLop/issues/63)
- Catalogs disappear after app crashes \#51 [\#51](https://github.com/SciQLop/SciQLop/issues/51)

**Merged pull requests:**

- Plot api v0.10 [\#62](https://github.com/SciQLop/SciQLop/pull/62) ([jeandet](https://github.com/jeandet))

## [v0.8.1](https://github.com/SciQlop/SciQLop/tree/v0.8.1) (2024-06-11)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.8.0...v0.8.1)

## [v0.8.0](https://github.com/SciQlop/SciQLop/tree/v0.8.0) (2024-06-11)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.7.1...v0.8.0)

**Implemented enhancements:**

- Delete event from plot [\#31](https://github.com/SciQLop/SciQLop/issues/31)

**Fixed bugs:**

- event marker appears only on 1 plot panel [\#35](https://github.com/SciQLop/SciQLop/issues/35)
- Main app window resized automatically [\#33](https://github.com/SciQLop/SciQLop/issues/33)
- Closing welcome panel causes crash [\#32](https://github.com/SciQLop/SciQLop/issues/32)

## [v0.7.1](https://github.com/SciQlop/SciQLop/tree/v0.7.1) (2024-04-10)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.7.0...v0.7.1)

## [v0.7.0](https://github.com/SciQlop/SciQLop/tree/v0.7.0) (2024-04-10)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.6.0...v0.7.0)

## [v0.6.0](https://github.com/SciQlop/SciQLop/tree/v0.6.0) (2024-03-25)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.5.5...v0.6.0)

**Implemented enhancements:**

- truncated plot legend  [\#30](https://github.com/SciQLop/SciQLop/issues/30)
- speed up events display on data [\#20](https://github.com/SciQLop/SciQLop/issues/20)

## [v0.5.5](https://github.com/SciQlop/SciQLop/tree/v0.5.5) (2024-02-09)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.5.4...v0.5.5)

**Merged pull requests:**

- update readme [\#28](https://github.com/SciQLop/SciQLop/pull/28) ([nicolasaunai](https://github.com/nicolasaunai))

## [v0.5.4](https://github.com/SciQlop/SciQLop/tree/v0.5.4) (2024-02-07)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.5.3...v0.5.4)

## [v0.5.3](https://github.com/SciQlop/SciQLop/tree/v0.5.3) (2024-02-07)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.5.2...v0.5.3)

## [v0.5.2](https://github.com/SciQlop/SciQLop/tree/v0.5.2) (2024-02-07)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.5.1...v0.5.2)

## [v0.5.1](https://github.com/SciQlop/SciQLop/tree/v0.5.1) (2024-02-07)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.5.0...v0.5.1)

## [v0.5.0](https://github.com/SciQlop/SciQLop/tree/v0.5.0) (2024-02-07)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.4.1...v0.5.0)

**Implemented enhancements:**

- delete virtual products  [\#24](https://github.com/SciQLop/SciQLop/issues/24)
- virtual product registration duplicate paths [\#23](https://github.com/SciQLop/SciQLop/issues/23)

## [v0.4.1](https://github.com/SciQlop/SciQLop/tree/v0.4.1) (2023-06-13)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.4.0...v0.4.1)

**Implemented enhancements:**

- colored span with color per catalog [\#14](https://github.com/SciQLop/SciQLop/issues/14)
- align spectros with time series plots [\#12](https://github.com/SciQLop/SciQLop/issues/12)

## [v0.4.0](https://github.com/SciQlop/SciQLop/tree/v0.4.0) (2023-06-12)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.3.0...v0.4.0)

**Implemented enhancements:**

- create and edit events graphically [\#11](https://github.com/SciQLop/SciQLop/issues/11)

## [v0.3.0](https://github.com/SciQlop/SciQLop/tree/v0.3.0) (2023-06-04)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.2.1...v0.3.0)

## [v0.2.1](https://github.com/SciQlop/SciQLop/tree/v0.2.1) (2023-04-25)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.1.1...v0.2.1)

## [v0.1.1](https://github.com/SciQlop/SciQLop/tree/v0.1.1) (2023-03-15)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/v0.1.0...v0.1.1)

**Closed issues:**

- Spectrograms [\#2](https://github.com/SciQLop/SciQLop/issues/2)

## [v0.1.0](https://github.com/SciQlop/SciQLop/tree/v0.1.0) (2022-11-29)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/zenodo-test...v0.1.0)

**Closed issues:**

- test-matrix [\#3](https://github.com/SciQLop/SciQLop/issues/3)

**Merged pull requests:**

- Switch to PySide2 [\#5](https://github.com/SciQLop/SciQLop/pull/5) ([jeandet](https://github.com/jeandet))

## [zenodo-test](https://github.com/SciQlop/SciQLop/tree/zenodo-test) (2020-01-10)

[Full Changelog](https://github.com/SciQlop/SciQLop/compare/5cbbc595e8f3bc4044e55c3ff967e6a4178f5b4d...zenodo-test)



\* *This Changelog was automatically generated by [github_changelog_generator](https://github.com/github-changelog-generator/github-changelog-generator)*
