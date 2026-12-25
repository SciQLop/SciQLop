from SciQLop.components.onboarding.backend.tour import Tour, TourStep
from SciQLop.components.onboarding.backend import actions, completions, targets
from SciQLop.components.shortcuts import shortcut_text
from SciQLop.core.ui.shortcuts import modifier_key_name

GETTING_STARTED = Tour(
    id="getting_started",
    title="Getting Started",
    description=(
        "A short walk through SciQLop: plot real data, navigate it, "
        "label events, and find the tools around them."
    ),
    steps=[
        TourStep(
            step_id="welcome",
            title="Welcome to SciQLop",
            body=(
                "This short tour plots real data, moves through it, labels an "
                "event and shows the tools around them. Try each step in the "
                "window, or just press Next. Escape leaves the tour; Help → "
                "Take a tour starts it again."
            ),
        ),
        TourStep(
            step_id="create_panel",
            title="Create a plot panel",
            body=(
                "Plots live in panels, and every plot of a panel shares the "
                "same time axis. Click the chart icon with a + to create your "
                "first panel, or press Next to have it created."
            ),
            resolver=targets.resolve_add_panel_button,
            completion=completions.panel_created,
            perform=actions.create_panel,
        ),
        TourStep(
            step_id="search_products",
            title="Search for data",
            body=(
                "Type a mission, instrument or parameter, then click a result "
                "to plot it. Try ACE MFI final and pick b_gse: the magnetic "
                "field measured by ACE. Or press Next to have it plotted."
            ),
            resolver=targets.skip_when_plotted(targets.resolve_search_overlay),
            completion=completions.plot_settled_in("create_panel"),
            perform=actions.plot_first_product,
        ),
        TourStep(
            step_id="navigate",
            title="Move through time",
            body=(
                "Scroll or drag on a plot to move in time, "
                f"{modifier_key_name()}+scroll to zoom. The bar under the panel "
                "sets an exact start and duration; Zoom limit is the longest "
                "range you can zoom out to. When a product has no data at "
                "these dates, the plot offers to go to its first or last data."
            ),
            resolver=targets.resolve_panel_with_its_bar,
        ),
        TourStep(
            step_id="open_products",
            title="Browse every product",
            body=(
                "Products lists everything you can plot. Under speasy are the "
                "data centres (AMDA, CDAWeb, CSA…), sorted by mission and "
                "instrument. Hover or click the icon to open it; the pin keeps "
                "a pane open."
            ),
            resolver=targets.unless_dock_visible(
                "Products", targets.side_tab_resolver("Products")),
            completion=completions.dock_visible("Products"),
        ),
        TourStep(
            step_id="add_more_data",
            title="Add more data",
            body=(
                "Drag a product onto the panel, such as the ACE solar wind "
                "density highlighted here. Drop it in the middle of a plot to "
                "overlay it, or near the top or bottom edge, where a blue area "
                "opens, for a new plot. Right-clicking a product offers the "
                "same choices."
            ),
            resolver=targets.in_dock("Products", targets.resolve_second_product),
            also_lit=(targets.resolve_panel_widget,),
        ),
        TourStep(
            step_id="properties",
            title="Change the look, save the result",
            body=(
                "Right-click a plot. Properties has the colours of its curves "
                "and its axes, Export saves an image or the Python code, and "
                "Panel templates keeps the layout for another day. The "
                "Properties icon, on the left edge, lists the whole panel."
            ),
            resolver=targets.resolve_panel_widget,
            also_lit=(targets.side_tab_resolver("Properties"),),
        ),
        TourStep(
            step_id="open_catalogs",
            title="Label time intervals",
            body=(
                "Catalogs are lists of time intervals — events — with their "
                "own attributes. Hover or click the icon to open Catalogs."
            ),
            resolver=targets.unless_dock_visible(
                "Catalogs", targets.side_tab_resolver("Catalogs")),
            completion=completions.dock_visible("Catalogs"),
        ),
        TourStep(
            step_id="catalog_sources",
            title="Where catalogs come from",
            body=(
                "'My catalogues' holds your own: double-click 'New catalogue…' "
                "and name it to make one. 'Shared' has the projects you share with other "
                "people, once signed in. 'Reference' has read-only lists, "
                "such as the ones published on AMDA."
            ),
            resolver=targets.in_dock("Catalogs", targets.resolve_catalog_tree),
        ),
        TourStep(
            step_id="show_catalog",
            title="Show the catalog on the panel",
            body=(
                "Drag your catalog from the list onto the panel. Its events "
                "show on the plots, and new ones can be added to it. A new "
                "catalog is empty, so the plots don't change yet. Any other "
                "catalog is shown the same way."
            ),
            resolver=targets.skip_when_events_can_be_added(
                targets.in_dock("Catalogs", targets.resolve_catalog_tree)),
            completion=completions.editable_catalog_added("create_panel"),
            also_lit=(targets.resolve_panel_widget,),
        ),
        TourStep(
            step_id="edit_events",
            title="Create an event",
            body=(
                "Set Catalog mode to Edit. 'Add to' names the catalog that "
                "gets the event; if there is none, New catalog… makes one on "
                "this panel. Shift+click on a plot where the event starts, "
                "then click where it ends. Drag its edges to adjust it."
            ),
            resolver=targets.resolve_catalog_chrome,
            also_lit=(targets.resolve_panel_widget,),
        ),
        TourStep(
            step_id="browse_events",
            title="Go from event to event",
            body=(
                "Select a catalog to list its events. With Catalog mode on "
                "Jump, the panel goes to the event you pick in the list."
            ),
            resolver=targets.in_dock("Catalogs", targets.resolve_catalogs_browser),
            also_lit=(targets.resolve_panel_with_its_bar,),
        ),
        TourStep(
            step_id="settings",
            title="Make it yours",
            body=(
                "Colour theme, keyboard shortcuts, plugins and workspaces are "
                "in Settings: hover or click the icon to open it. A new theme "
                "applies at once."
            ),
            resolver=targets.side_tab_resolver("Settings"),
        ),
        TourStep(
            step_id="finish",
            title="You're all set",
            body=(
                f"{shortcut_text('app.command_palette')} finds any action by "
                "name. Tools → Open JupyterLab drives this very session from "
                "Python, and Tools → Plugin Store adds data sources and tools. "
                "Help → Guides shows each gesture as a short animation; Help → "
                "Take a tour replays this one."
            ),
        ),
    ],
)
