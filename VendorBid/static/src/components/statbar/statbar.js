import { Component, t, useProps } from "@odoo/owl";

export class StatBar extends Component {
    static template = 'supplies.statbar';
    props = useProps({
        rfp_stats: t.any(),
    });
}
