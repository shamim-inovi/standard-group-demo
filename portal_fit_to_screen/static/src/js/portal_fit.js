// Every portal page (/my/...): Normal width (the website's centred column) or Fit to screen (the
// whole window): the website's header, the page and the footer all widen (the CSS of the
// template portal_fit_to_screen.portal_fit_layout, on the html class o_portal_fit, applied before
// the page shows). One choice for every portal page, kept in the browser. A page that lays its
// own blocks out can listen to the "portal_fit:change" event (detail.on).
(function () {
    function init() {
        const wrap = document.querySelector('#wrapwrap.o_portal #wrap');
        if (!wrap || document.querySelector('.o_portal_fit_toggle')) {
            return;
        }
        const fitKey = 'portal_fit_to_screen';
        const html = document.documentElement;
        const fit = document.createElement('button');
        fit.type = 'button';
        fit.className = 'btn btn-sm btn-link o_portal_fit_toggle text-nowrap';
        const render = () => {
            const on = html.classList.contains('o_portal_fit');
            fit.innerHTML = on
                ? '<i class="oi me-1 align-middle" data-icon="fullscreen_exit"></i>Normal width'
                : '<i class="oi me-1 align-middle" data-icon="fullscreen"></i>Fit to screen';
            fit.title = on ? 'Back to the centred page width' : 'Use the whole width of the window';
            fit.setAttribute('aria-pressed', on ? 'true' : 'false');
        };
        fit.addEventListener('click', () => {
            const on = !html.classList.contains('o_portal_fit');
            html.classList.toggle('o_portal_fit', on);
            localStorage.setItem(fitKey, on ? '1' : '0');
            render();
            document.dispatchEvent(new CustomEvent('portal_fit:change', { detail: { on } }));
        });
        render();
        // in the breadcrumb's row; a page without one (My Account): a row of its own on top
        const crumbs = document.querySelector('div.o_portal.container > .d-flex');
        if (crumbs) {
            crumbs.append(fit);
        } else {
            const row = document.createElement('div');
            row.className = 'd-flex justify-content-end';
            row.append(fit);
            (wrap.firstElementChild || wrap).prepend(row);
        }
    }
    // the frontend bundle may load after DOMContentLoaded (lazy)
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
