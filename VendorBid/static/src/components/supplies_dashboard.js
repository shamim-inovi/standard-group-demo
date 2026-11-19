// Odoo 20 (Owl 3): proxy() replaces useState, signals hold the two selections bound by t-model,
// and useOnChange replaces useEffect with a dependency list.
import { Component, onWillStart, proxy, signal, useOnChange } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { Layout } from "@web/search/layout";
import { useService } from "@web/core/utils/hooks";
import { StatBar } from "./statbar/statbar";
import { Graph } from "./graph/graph";
import { CompanyCard } from "./company_card/company_card";
import { formatAmount, getDateInterval, groupProducts, getCurrency } from './utils';


export class SuppliesDashboard extends Component {
    static template = 'supplies.dashboard';
    static components = { Layout, Graph, StatBar, CompanyCard };

    selectedSupplierId = signal("0");
    selectedPeriod = signal("0");

    setup() {
        this.timeperiods = [
            { tag: 'this_week', label: 'This Week' },
            { tag: 'last_week', label: 'Last Week' },
            { tag: 'last_month', label: 'Last Month' },
            { tag: 'last_year', label: 'Last Year' },
        ];
        this.state = proxy({
            suppliers: [],
            currency: '',
            productLineIds: [],
            productLines: [],
            rfpPurchaseChartData: null,
            rfqStatusChartData: null,
            rfp: {
                'accepted': 0,
                'submitted': 0,
                'total_amount': 0,
            }
        });
        this.orm = useService('orm');

        onWillStart(async () => {
            await this.getSuppliers();
        });

        useOnChange(
            () => [this.selectedSupplierId(), this.selectedPeriod()],
            (supplierId) => {
                if (supplierId !== "0") {
                    this.getRequestForPurchases();
                } else {
                    this.state.rfp = { accepted: 0, submitted: 0, total_amount: 0 };
                    this.state.rfpPurchaseChartData = null;
                    this.state.rfqStatusChartData = null;
                    this.state.productLines = [];
                }
            }
        );

        useOnChange(
            () => [this.state.productLineIds],
            (productLineIds) => {
                if (productLineIds.length) {
                    this.getProductLines();
                } else {
                    this.state.productLines = [];
                }
            }
        );
    }

    async getSuppliers() {
        const suppliers = await this.orm.searchRead('res.partner', [['supplier_rank', '>', 0]], ['name', 'image_1920', 'street']);
        this.state.suppliers = suppliers;
    }

    setRfpPurchaseData(purchase_orders) {
        if (purchase_orders.length == 0) {
            this.state.rfpPurchaseChartData = null;
            return;
        }
        const data = {
            labels: purchase_orders.map(po => po.name),
            datasets: [
                {
                    label: 'Total Amount',
                    data: purchase_orders.map(po => po.amount_untaxed)
                }
            ]
        };
        this.state.rfpPurchaseChartData = data;
    }

    setRFQStatusData(rfqs) {
        if (rfqs.length == 0) {
            this.state.rfqStatusChartData = null;
            return;
        }
        const purchase = rfqs.filter(r => r.state === 'purchase').length;
        const draft = rfqs.filter(r => r.state === 'draft').length;
        const cancel = rfqs.filter(r => r.state === 'cancel').length;
        const data = {
            labels: ['Accepted', 'Draft', 'Cancelled'],
            datasets: [
                {
                    label: 'Count',
                    data: [purchase, draft, cancel],
                    backgroundColor: [
                        '#06d6a0',
                        '#468faf',
                        'rgb(255, 99, 132)'
                    ],
                }
            ]
        };
        this.state.rfqStatusChartData = data;
    }

    async getRequestForPurchases() {
        const rfq_domain = [['rfp_id', '!=', false]];
        const purchase_order_domain = [['state', '=', 'purchase']];
        const supplierId = this.selectedSupplierId();
        const period = this.selectedPeriod();
        if (supplierId !== "0") {
            const supplerIdInt = parseInt(supplierId);
            const partner_subdomain = ['partner_id', '=', supplerIdInt];
            rfq_domain.push(partner_subdomain);
            purchase_order_domain.push(partner_subdomain);
        } else {
            return;
        }
        if (period !== "0") {
            const { start: startDate, end: endDate } = getDateInterval(period);
            rfq_domain.push(...[['create_date', '>=', startDate], ['create_date', '<=', endDate]]);
            purchase_order_domain.push(['date_approve', '>=', startDate], ['date_approve', '<=', endDate]);
        }

        const purchase_orders = await this.orm.call(
            'purchase.order',
            'get_purchase_order_sudo',
            [purchase_order_domain, ['name', 'amount_untaxed', 'order_line']]
        );
        const rfqs = await this.orm.call(
            'purchase.order',
            'get_purchase_order_sudo',
            [rfq_domain, ['state']]
        );
        const submitted = rfqs.length;
        const accepted = purchase_orders.length;
        let total_amount = purchase_orders.reduce((acc, r) => acc + r.amount_untaxed, 0);
        if (!isNaN(total_amount) && total_amount > 0) {
            total_amount = formatAmount(total_amount);
        }
        const productLineIds = purchase_orders.map(r => r.order_line).flat();
        this.state.productLineIds = productLineIds;
        this.state.rfp = { accepted, submitted, total_amount };
        this.setRfpPurchaseData(purchase_orders);
        this.setRFQStatusData(rfqs);
    }

    async getProductLines() {
        const productLines = await this.orm.searchRead(
            'purchase.order.line',
            [['id', 'in', this.state.productLineIds]],
            ['product_id', 'currency_id', 'product_name', 'product_qty', 'price_unit', 'price_subtotal', 'product_image', 'rfp_id']
        );
        this.state.productLines = groupProducts(productLines);
        this.state.currency = getCurrency(productLines);
    }
}

registry.category("actions").add("supplies.dashboard", SuppliesDashboard);
