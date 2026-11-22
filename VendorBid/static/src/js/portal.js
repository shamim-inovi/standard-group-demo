// Supplier quotation form (/my/supplies/<requisition>): line totals and the grand total, live
document.addEventListener('DOMContentLoaded', function () {
    const format = (value) => value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

    function lineTotal(lineId) {
        const quantityEl = document.querySelector(`[data-qty-line-id='${lineId}']`);
        const priceUnitInput = document.querySelector(`input[name='line-${lineId}-price_unit']`);
        const deliveryChargeInput = document.querySelector(`input[name='line-${lineId}-delivery_charge']`);
        const taxInput = document.querySelector(`input[name='line-${lineId}-tax']`);
        if (!quantityEl || !priceUnitInput || !deliveryChargeInput) {
            return 0;
        }
        const quantity = parseFloat(quantityEl.dataset.qty) || 0;
        const priceUnit = parseFloat(priceUnitInput.value) || 0;
        const deliveryCharge = parseFloat(deliveryChargeInput.value) || 0;
        const tax = taxInput ? parseFloat(taxInput.value) || 0 : 0;
        const subtotal = quantity * priceUnit + deliveryCharge;
        return subtotal + subtotal * (tax / 100);
    }

    function refresh() {
        let grandTotal = 0;
        document.querySelectorAll('.line_subtotal').forEach((span) => {
            const total = lineTotal(span.dataset.lineId);
            span.textContent = format(total);
            grandTotal += total;
        });
        const grandTotalEl = document.getElementById('vendorbid_grand_total');
        if (grandTotalEl) {
            grandTotalEl.textContent = format(grandTotal);
        }
    }

    // the currency chosen: its symbol everywhere on the form
    const currencySelect = document.getElementById('vendorbid_currency');
    if (currencySelect) {
        currencySelect.addEventListener('change', () => {
            const symbol = currencySelect.selectedOptions[0]?.dataset.symbol || '';
            document.querySelectorAll('.o_vb_symbol').forEach((el) => {
                el.textContent = symbol;
            });
        });
    }

    document.querySelectorAll('.input_price_unit, .input_delivery_charge, .input_tax').forEach((input) => {
        input.addEventListener('input', refresh);
    });
    refresh();
});
