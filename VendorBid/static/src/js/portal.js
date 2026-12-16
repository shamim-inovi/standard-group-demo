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

// The vendor's requisition and quotation pages: every block (card) can be made taller or shorter
// with its corner handle, and blocks side by side wider or narrower with the handle between them;
// the sizes are kept in the browser per page, "Reset layout" forgets them
document.addEventListener('DOMContentLoaded', function () {
    const root = document.querySelector('.o_vb_fb');
    if (!root) {
        return;
    }
    // the questions (chatter) beside the page when it is wide enough, under it otherwise, as in
    // Odoo's own forms: the page's blocks in a main column, the chatter in a side column, and the
    // CSS (a container query on the page's width) puts them side by side or one under the other
    const chatter = root.querySelector('#vb_questions');
    if (chatter) {
        let block = chatter;
        while (block.parentElement !== root) {
            block = block.parentElement;
        }
        const layout = document.createElement('div');
        layout.className = 'o_vb_layout';
        const main = document.createElement('div');
        main.className = 'o_vb_main';
        const side = document.createElement('aside');
        side.className = 'o_vb_side';
        [...root.children].forEach((child) => child !== block && main.appendChild(child));
        side.appendChild(block);
        layout.append(main, side);
        root.appendChild(layout);
    }
    const cards = [...root.querySelectorAll('.card')].filter((card) => !card.parentElement.closest('.card'));
    const key = 'vb_layout:' + location.pathname;
    let saved = {};
    try {
        saved = JSON.parse(localStorage.getItem(key) || '{}');
    } catch {
        saved = {};
    }
    // the header (title, status, total) stays at the top on scroll: no height handle for it
    const head = cards[0];
    cards.forEach((card, index) => {
        card.classList.add('o_vb_block');
        if (card === head) {
            return;
        }
        card.classList.add('o_vb_resizable');
        if (saved[index]) {
            card.style.height = saved[index] + 'px';
        }
    });

    // blocks side by side in one row: a handle between them drags the split left or right
    const widthKey = key + ':w';
    let savedWidths = {};
    try {
        savedWidths = JSON.parse(localStorage.getItem(widthKey) || '{}');
    } catch {
        savedWidths = {};
    }
    const rows = [];
    [...root.querySelectorAll('.row')].forEach((row) => {
        const cols = [...row.children].filter((col) => cards.some((card) => col.contains(card) && card.closest('.row') === row));
        if (cols.length >= 2 && cols.length === row.children.length) {
            rows.push({ row, cols, handles: [] });
            // blocks side by side take the row's height: their corner handle could not change it
            cols.forEach((col) => col.querySelectorAll('.o_vb_resizable').forEach((card) => {
                card.classList.remove('o_vb_resizable');
                card.style.removeProperty('height');
            }));
        }
    });
    const sameLine = (a, b) => Math.abs(a.getBoundingClientRect().top - b.getBoundingClientRect().top) < 2;
    const setWidth = (col, pct) => {
        col.style.flex = '0 0 auto';
        col.style.width = pct + '%';
    };
    const clearWidths = (entry) => entry.cols.forEach((col) => {
        col.style.removeProperty('flex');
        col.style.removeProperty('width');
    });
    const placeHandles = (entry) => {
        const rowBox = entry.row.getBoundingClientRect();
        entry.handles.forEach((handle, i) => {
            const left = entry.cols[i];
            const right = entry.cols[i + 1];
            if (!sameLine(left, right)) {
                handle.hidden = true;
                return;
            }
            // in the gutter: between the left block's card and the right one's
            const leftCard = left.querySelector('.o_vb_block').getBoundingClientRect();
            const rightCard = right.querySelector('.o_vb_block').getBoundingClientRect();
            handle.hidden = false;
            handle.style.left = ((leftCard.right + rightCard.left) / 2 - rowBox.left) + 'px';
            handle.style.top = (leftCard.top - rowBox.top) + 'px';
            handle.style.height = Math.max(leftCard.height, rightCard.height) + 'px';
        });
    };
    const layoutRows = () => rows.forEach((entry, index) => {
        clearWidths(entry);
        const allOnOneLine = entry.cols.every((col) => sameLine(col, entry.cols[0]));
        if (allOnOneLine && savedWidths[index]) {
            entry.cols.forEach((col, i) => savedWidths[index][i] && setWidth(col, savedWidths[index][i]));
        }
        placeHandles(entry);
    });
    rows.forEach((entry, index) => {
        entry.row.classList.add('o_vb_split_row');
        entry.cols.slice(0, -1).forEach((left, i) => {
            const right = entry.cols[i + 1];
            const handle = document.createElement('div');
            handle.className = 'o_vb_col_handle';
            handle.title = 'Drag to make the blocks wider or narrower';
            handle.addEventListener('pointerdown', (event) => {
                event.preventDefault();
                handle.setPointerCapture(event.pointerId);
                handle.classList.add('o_vb_dragging');
                const rowWidth = entry.row.getBoundingClientRect().width;
                // fix every block's width first, so only these two change
                entry.cols.forEach((col) => setWidth(col, col.getBoundingClientRect().width / rowWidth * 100));
                const startX = event.clientX;
                const leftStart = left.getBoundingClientRect().width / rowWidth * 100;
                const pair = leftStart + right.getBoundingClientRect().width / rowWidth * 100;
                const minimum = Math.min(20, pair / 3);
                const move = (ev) => {
                    const leftPct = Math.min(pair - minimum, Math.max(minimum, leftStart + (ev.clientX - startX) / rowWidth * 100));
                    setWidth(left, leftPct);
                    setWidth(right, pair - leftPct);
                    rows.forEach(placeHandles);
                };
                const stop = () => {
                    handle.removeEventListener('pointermove', move);
                    handle.removeEventListener('pointerup', stop);
                    handle.classList.remove('o_vb_dragging');
                    savedWidths[index] = entry.cols.map((col) => parseFloat(col.style.width));
                    localStorage.setItem(widthKey, JSON.stringify(savedWidths));
                    reset.hidden = false;
                };
                handle.addEventListener('pointermove', move);
                handle.addEventListener('pointerup', stop);
            });
            entry.row.appendChild(handle);
            entry.handles.push(handle);
        });
    });
    window.addEventListener('resize', layoutRows);

    // the header's compact copy shows at the top once the header scrolls under it; the side chatter
    // takes the window's height. Both sit under the website's header when that one is fixed (--vb-top).
    // The copy takes no room on the page (a sticky bar of no height): a header that shrank in place
    // made the browser move the page (scroll anchoring), unstick it, and blink
    let ticking = false;
    const siteHeader = document.querySelector('header#top');
    let headBar = null;
    if (head) {
        headBar = document.createElement('div');
        headBar.className = 'o_vb_headbar';
        headBar.setAttribute('aria-hidden', 'true');
        const copy = head.cloneNode(true);
        copy.classList.remove('o_vb_block', 'o_vb_resizable', 'mb-4');
        copy.querySelectorAll('[id]').forEach((el) => el.removeAttribute('id'));
        headBar.appendChild(copy);
        head.before(headBar);
    }
    const onScroll = () => {
        ticking = false;
        let top = 0;
        if (siteHeader && ['fixed', 'sticky'].includes(getComputedStyle(siteHeader).position)) {
            top = Math.max(0, siteHeader.getBoundingClientRect().bottom);
        }
        root.style.setProperty('--vb-top', top + 'px');
        if (headBar) {
            // once the title row of the header is under the top
            const show = head.getBoundingClientRect().top + 48 < top;
            if (show !== headBar.classList.contains('o_vb_show')) {
                headBar.classList.toggle('o_vb_show', show);
                headBar.setAttribute('aria-hidden', show ? 'false' : 'true');
            }
        }
    };
    window.addEventListener('scroll', () => {
        if (!ticking) {
            ticking = true;
            requestAnimationFrame(onScroll);
        }
    }, { passive: true });
    window.addEventListener('resize', onScroll);
    onScroll();
    // the height handle of a block: a grip at the middle of its bottom edge, dragged up or down
    const saveHeights = () => {
        const heights = {};
        cards.forEach((card, index) => {
            if (card.style.height && card.classList.contains('o_vb_resizable')) {
                heights[index] = parseInt(card.style.height, 10);
            }
        });
        if (Object.keys(heights).length) {
            localStorage.setItem(key, JSON.stringify(heights));
        } else {
            localStorage.removeItem(key);
        }
        reset.hidden = !Object.keys(heights).length && !Object.keys(savedWidths).length;
    };
    const heightHandles = [];
    const placeHeightHandle = ({ card, handle }) => {
        const layout = card.closest('.o_vb_layout');
        // the chatter beside the page takes the window's height: no handle there
        const fixed = card.closest('.o_vb_side') && layout && getComputedStyle(layout).display === 'flex';
        if (fixed || !card.offsetParent) {
            handle.hidden = true;
            return;
        }
        handle.hidden = false;
        const box = handle.parentElement.getBoundingClientRect();
        const c = card.getBoundingClientRect();
        handle.style.top = (c.bottom - box.top - 7) + 'px';
        handle.style.left = (c.left - box.left + c.width / 2) + 'px';
    };
    cards.filter((card) => card.classList.contains('o_vb_resizable')).forEach((card) => {
        const parent = card.parentElement;
        if (getComputedStyle(parent).position === 'static') {
            parent.style.position = 'relative';
        }
        const handle = document.createElement('div');
        handle.className = 'o_vb_height_handle';
        handle.title = 'Drag to make the block taller or shorter';
        handle.addEventListener('pointerdown', (event) => {
            event.preventDefault();
            handle.setPointerCapture(event.pointerId);
            handle.classList.add('o_vb_dragging');
            const startY = event.clientY;
            const startHeight = card.getBoundingClientRect().height;
            const move = (ev) => {
                card.style.height = Math.max(56, startHeight + ev.clientY - startY) + 'px';
            };
            const stop = () => {
                handle.removeEventListener('pointermove', move);
                handle.removeEventListener('pointerup', stop);
                handle.classList.remove('o_vb_dragging');
                saveHeights();
            };
            handle.addEventListener('pointermove', move);
            handle.addEventListener('pointerup', stop);
        });
        parent.appendChild(handle);
        heightHandles.push({ card, handle });
    });
    const placeAll = () => {
        rows.forEach(placeHandles);
        heightHandles.forEach(placeHeightHandle);
    };
    // a block made taller moves the handles below it
    if (window.ResizeObserver) {
        const observer = new ResizeObserver(placeAll);
        cards.forEach((card) => observer.observe(card));
        observer.observe(root);
    }
    window.addEventListener('resize', placeAll);

    const reset = document.createElement('button');
    reset.type = 'button';
    reset.className = 'btn btn-sm btn-link o_vb_reset_layout';
    reset.textContent = 'Reset layout';
    reset.title = 'Give every block its own height again';
    reset.hidden = !Object.keys(saved).length && !Object.keys(savedWidths).length;
    reset.addEventListener('click', () => {
        cards.forEach((card) => card.style.removeProperty('height'));
        localStorage.removeItem(key);
        savedWidths = {};
        localStorage.removeItem(widthKey);
        layoutRows();
        reset.hidden = true;
    });
    // Normal width (the website's centred column) or Fit to screen (the whole window), for both
    // pages, kept in the browser
    const fitKey = 'vb_layout:fit';
    const fit = document.createElement('button');
    fit.type = 'button';
    fit.className = 'btn btn-sm btn-link o_vb_fit_toggle';
    // the portal layout's own centred column (breadcrumb included) widens too
    const frames = [root];
    if (root.parentElement.classList.contains('container')) {
        frames.push(root.parentElement);
    }
    // and the breadcrumb above it (portal.portal_layout's div.o_portal.container)
    const crumbs = [...document.querySelectorAll('div.o_portal.container')].find((div) => !div.contains(root));
    if (crumbs) {
        frames.push(crumbs);
    }
    const applyFit = (on) => {
        frames.forEach((frame) => {
            frame.classList.toggle('container', !on);
            frame.classList.toggle('container-fluid', on);
        });
        const wide = frames.length > 1;
        frames.slice(1).forEach((frame) => frame.classList.toggle('px-lg-4', on));
        root.classList.toggle('px-lg-4', on && !wide);
        root.classList.toggle('px-0', on && wide);
        fit.innerHTML = on
            ? '<i class="oi me-1 align-middle" data-icon="fullscreen_exit"></i>Normal width'
            : '<i class="oi me-1 align-middle" data-icon="fullscreen"></i>Fit to screen';
        fit.title = on ? 'Back to the centred page width' : 'Use the whole width of the window';
        fit.setAttribute('aria-pressed', on ? 'true' : 'false');
    };
    fit.addEventListener('click', () => {
        const on = !root.classList.contains('container-fluid');
        applyFit(on);
        localStorage.setItem(fitKey, on ? '1' : '0');
        layoutRows();
    });
    applyFit(localStorage.getItem(fitKey) === '1');
    const toolbar = document.createElement('div');
    toolbar.className = 'o_vb_toolbar';
    toolbar.append(fit, reset);
    root.prepend(toolbar);
    layoutRows();

    placeAll();
});
