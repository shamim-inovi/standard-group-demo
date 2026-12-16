// Supplier quotation form (/my/supplies/<requisition>): line totals, the charges the vendor adds
// (freight, insurance...), subtotal, charges and total, live
document.addEventListener('DOMContentLoaded', function () {
    const format = (value) => value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

    function lineTotal(lineId) {
        const quantityEl = document.querySelector(`[data-qty-line-id='${lineId}']`);
        const priceUnitInput = document.querySelector(`input[name='line-${lineId}-price_unit']`);
        if (!quantityEl || !priceUnitInput) {
            return 0;
        }
        const quantity = parseFloat(quantityEl.dataset.qty) || 0;
        const priceUnit = parseFloat(priceUnitInput.value) || 0;
        return quantity * priceUnit;
    }

    function setText(id, value) {
        const el = document.getElementById(id);
        if (el) {
            el.textContent = format(value);
        }
    }

    function refresh() {
        let products = 0;
        document.querySelectorAll('.line_subtotal').forEach((span) => {
            const total = lineTotal(span.dataset.lineId);
            span.textContent = format(total);
            products += total;
        });
        let charges = 0;
        document.querySelectorAll('#vendorbid_charges .input_charge').forEach((input) => {
            charges += parseFloat(input.value) || 0;
        });
        setText('vendorbid_products_total', products);
        setText('vendorbid_charges_total', charges);
        setText('vendorbid_grand_total', products + charges);
    }

    // the currency chosen: its symbol everywhere on the form
    const currencySelect = document.getElementById('vendorbid_currency');
    const currentSymbol = () => currencySelect?.selectedOptions[0]?.dataset.symbol;
    if (currencySelect) {
        currencySelect.addEventListener('change', () => {
            const symbol = currentSymbol() || '';
            document.querySelectorAll('.o_vb_symbol').forEach((el) => {
                el.textContent = symbol;
            });
        });
    }

    // charges: a row per charge, numbered after the existing ones
    const chargesBody = document.querySelector('#vendorbid_charges tbody');
    const chargeTemplate = document.getElementById('vendorbid_charge_template');
    let chargeIndex = chargesBody ? chargesBody.querySelectorAll('.o_vb_charge_row').length : 0;
    document.getElementById('vendorbid_add_charge')?.addEventListener('click', () => {
        const html = chargeTemplate.innerHTML.replaceAll('__N__', String(chargeIndex++));
        chargesBody.insertAdjacentHTML('beforeend', html);
        const row = chargesBody.lastElementChild;
        const symbol = currentSymbol();
        if (symbol) {
            row.querySelectorAll('.o_vb_symbol').forEach((el) => { el.textContent = symbol; });
        }
        row.querySelector('input[type=number]')?.focus();
    });
    chargesBody?.addEventListener('click', (ev) => {
        const button = ev.target.closest('.o_vb_charge_remove');
        if (button) {
            button.closest('tr').remove();
            refresh();
        }
    });

    document.addEventListener('input', (ev) => {
        if (ev.target.matches('.input_price_unit, .input_charge')) {
            refresh();
        }
    });
    refresh();
});
