import { Component, t, useProps } from "@odoo/owl";
import { getImageDataURI } from "../utils";

export class CompanyCard extends Component {
    static template = 'supplies.company_card';
    props = useProps({
        supplierId: t.string(),
        all_suppliers: t.any(),
    });

    // Odoo 20 (Owl 3): derived from the props, recomputed on each render
    get supplier() {
        const supplierId = parseInt(this.props.supplierId);
        const supplier = this.props.all_suppliers.find(s => s.id === supplierId);
        return supplier ? { ...supplier, image: getImageDataURI(supplier.image_1920) } : null;
    }
}
