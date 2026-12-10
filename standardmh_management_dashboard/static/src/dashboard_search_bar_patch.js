import { onWillUnmount } from "@odoo/owl";
import { patch } from "@web/core/utils/patch";
import { DashboardSearchBar } from "@spreadsheet_dashboard/bundle/dashboard_action/dashboard_search_bar/dashboard_search_bar";

/**
 * Odoo 20 refreshes the search bar's facets only after SET_MANY_GLOBAL_FILTER_VALUE, while a value
 * picked in the search bar (or a facet's x) dispatches SET_GLOBAL_FILTER_VALUE: the filter applied,
 * but no facet showed it nor let the user remove it. Refresh them after both.
 */
patch(DashboardSearchBar.prototype, {
    setup() {
        super.setup(...arguments);
        const model = this.props.model;
        const listener = {};
        model.on("command-dispatched", listener, (command) => {
            if (command.type === "SET_GLOBAL_FILTER_VALUE") {
                this.searchModel._refreshFacets();
            }
        });
        onWillUnmount(() => model.off("command-dispatched", listener));
    },
});
