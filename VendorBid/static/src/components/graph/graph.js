import { Component, onWillStart, signal, t, useEffect, useProps } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";

// Odoo 20 (Owl 3): props come from useProps, the canvas from a signal ref, and the effect
// re-runs by itself whenever the chart data (a reactive prop) changes.
export class Graph extends Component {
    static template = 'supplies.graph';
    props = useProps({
        title: t.string().optional(),
        type: t.string(),
        data: t.any(),
    });
    chartRef = signal.ref();

    setup() {
        onWillStart(async () => {
            // Odoo's own Chart.js (4.x), no CDN
            await loadBundle("web.chartjs_lib");
        });

        useEffect(() => {
            const canvas = this.chartRef();
            // plain copy: Chart.js mutates its data, keep it away from the reactive state
            const data = this.props.data && JSON.parse(JSON.stringify(this.props.data));
            const { type, title } = this.props;
            if (!canvas || !data) {
                return;
            }
            const chart = new Chart(canvas, {
                type,
                data,
                options: {
                    responsive: true,
                    plugins: {
                        legend: {
                            position: 'bottom',
                        },
                        title: {
                            display: true,
                            text: title,
                            position: 'bottom',
                        }
                    }
                }
            });
            return () => chart.destroy();
        });
    }
}
