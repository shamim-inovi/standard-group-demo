// Demo shortcut for the supplier registration form: open /supplies/register?demo=1 and, once
// the OTP is verified, choose the supplier's country of origin (Bangladesh, China, Malaysia): "Fill
// demo data" fills every field with a supplier of that country (company, address, country,
// people, phones, bank, certification) and attaches sample documents (a generated PDF, a logo and
// a stamp). Without ?demo=1 nothing is shown.
(function () {
    'use strict';

    // the demo suppliers of each country; the company name and address come from the server
    // (/supplies/register/demo-company), `company` is the fallback when it cannot give one
    const COUNTRIES = {
        BD: {
            label: 'Bangladesh',
            company: ['Karnaphuli Kraft Papers Ltd', 'Kalurghat Heavy Industrial Area', 'Chattogram'],
            firstNames: ['Rafiqul', 'Nasrin', 'Kamal', 'Farhana', 'Shahidul', 'Tahmina', 'Mizanur',
                'Sabina', 'Anisur', 'Rokeya', 'Habibur', 'Nusrat', 'Jahangir', 'Sharmin', 'Mahbubur', 'Ayesha'],
            lastNames: ['Islam', 'Akter', 'Hossain', 'Rahman', 'Chowdhury', 'Ahmed', 'Karim', 'Sultana',
                'Haque', 'Begum', 'Uddin', 'Khan', 'Siddiqui', 'Talukder', 'Mia', 'Sarker'],
            phones: () => ['+880 1711 ' + randomDigits(6), '+880 1819 ' + randomDigits(6)],
            banks: [['Dutch-Bangla Bank PLC', 'DBBLBDDH'], ['BRAC Bank PLC', 'BRAKBDDH'],
                ['Eastern Bank PLC', 'EBLDBDDH']],
            iban: () => 'BD' + randomDigits(18),
            accNumber: () => randomDigits(13),
            certifyingBody: 'Bureau Veritas Bangladesh',
            signatoryTitle: 'Managing Director',
            domain: 'com.bd',
        },
        CN: {
            label: 'China',
            company: ['Shandong Huatai Paper Co., Ltd.', 'No. 1 Industrial Road, Rizhao Economic Zone', 'Rizhao, Shandong'],
            // family name first
            firstNames: ['Wang', 'Li', 'Zhang', 'Liu', 'Chen', 'Yang', 'Zhao', 'Huang', 'Zhou', 'Wu',
                'Xu', 'Sun', 'Ma', 'Zhu', 'Hu', 'Guo'],
            lastNames: ['Wei', 'Fang', 'Na', 'Min', 'Jing', 'Lei', 'Jun', 'Yan', 'Tao', 'Ming', 'Hui',
                'Qiang', 'Xiu Ying', 'Jian Guo', 'Hai Yan', 'Zhi Hao'],
            phones: () => ['+86 138 ' + randomDigits(4) + ' ' + randomDigits(4),
                '+86 21 ' + randomDigits(4) + ' ' + randomDigits(4)],
            banks: [['Bank of China', 'BKCHCNBJ'], ['Industrial and Commercial Bank of China', 'ICBKCNBJ'],
                ['China Construction Bank', 'PCBCCNBJ']],
            iban: () => '',  // China has no IBAN
            accNumber: () => randomDigits(19),
            certifyingBody: 'China Quality Certification Centre (CQC)',
            signatoryTitle: 'General Manager',
            domain: 'com.cn',
        },
        MY: {
            label: 'Malaysia',
            company: ['Penang Paper Mills Sdn. Bhd.', 'Lot 5, Jalan Perusahaan 2, Prai Industrial Estate', 'Prai, Penang'],
            // whole names: Malay, Chinese and Indian names do not mix
            names: ['Ahmad Faizal bin Ismail', 'Siti Aminah binti Rahman', 'Muhammad Hafiz bin Osman',
                'Nurul Huda binti Hassan', 'Farah Azizah binti Yusof', 'Tan Mei Ling', 'Lim Wei Jie',
                'Wong Kok Leong', 'Lee Siew Lan', 'Chong Chee Keong', 'Ng Hui Min', 'Raj Kumar a/l Selvam',
                'Priya Devi a/p Murugan', 'Suresh a/l Rajendran', 'Kavitha a/p Krishnan', 'Goh Boon Huat'],
            phones: () => ['+60 12-' + randomDigits(3) + ' ' + randomDigits(4),
                '+60 3-' + randomDigits(4) + ' ' + randomDigits(4)],
            banks: [['Malayan Banking Berhad (Maybank)', 'MBBEMYKL'], ['CIMB Bank Berhad', 'CIBBMYKL'],
                ['Public Bank Berhad', 'PBBEMYKL']],
            iban: () => '',  // Malaysia has no IBAN
            accNumber: () => randomDigits(12),
            certifyingBody: 'SIRIM QAS International',
            signatoryTitle: 'Managing Director',
            domain: 'com.my',
        },
    };

    function randomDigits(n) {
        let out = '';
        for (let i = 0; i < n; i++) {
            out += Math.floor(Math.random() * 10);
        }
        return out;
    }

    function isoDate(daysFromToday) {
        const d = new Date();
        d.setDate(d.getDate() + daysFromToday);
        return d.toISOString().slice(0, 10);
    }

    // a small but valid one-page PDF, with the document's title on it
    function samplePdf(title) {
        const text = `Sample document: ${title}`.replace(/[()\\]/g, '');
        const stream = `BT /F1 18 Tf 72 720 Td (${text}) Tj ET`;
        const objects = [
            '<< /Type /Catalog /Pages 2 0 R >>',
            '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
            '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
            `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
            '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
        ];
        let pdf = '%PDF-1.4\n';
        const offsets = [];
        objects.forEach((body, i) => {
            offsets.push(pdf.length);
            pdf += `${i + 1} 0 obj\n${body}\nendobj\n`;
        });
        const xref = pdf.length;
        pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
        offsets.forEach((o) => {
            pdf += `${String(o).padStart(10, '0')} 00000 n \n`;
        });
        pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
        return new File([pdf], `${title.toLowerCase().replace(/\W+/g, '_')}.pdf`, { type: 'application/pdf' });
    }

    // a square PNG with initials: the logo, or a round stamp
    function samplePng(label, filename, round) {
        return new Promise((resolve) => {
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = 256;
            const ctx = canvas.getContext('2d');
            ctx.fillStyle = '#ffffff';
            ctx.fillRect(0, 0, 256, 256);
            ctx.strokeStyle = ctx.fillStyle = round ? '#1d4ed8' : '#7c4a1e';
            ctx.lineWidth = 10;
            if (round) {
                ctx.beginPath();
                ctx.arc(128, 128, 110, 0, 2 * Math.PI);
                ctx.stroke();
            } else {
                ctx.fillRect(16, 16, 224, 224);
                ctx.fillStyle = '#ffffff';
            }
            ctx.font = 'bold 84px sans-serif';
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(label, 128, 132);
            canvas.toBlob((blob) => resolve(new File([blob], filename, { type: 'image/png' })), 'image/png');
        });
    }

    function setValue(form, name, value) {
        const el = form.querySelector(`[name="${name}"]`);
        if (!el) {
            return;
        }
        el.value = value;
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function setFile(input, file) {
        const transfer = new DataTransfer();
        transfer.items.add(file);
        input.files = transfer.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
    }

    function pickOption(form, name, preferredText) {
        const select = form.querySelector(`select[name="${name}"]`);
        if (!select) {
            return;
        }
        const options = [...select.options].filter((o) => o.value);
        const preferred = options.find((o) => preferredText && o.text.toLowerCase().includes(preferredText));
        const option = preferred || options[0];
        if (option) {
            select.value = option.value;
            select.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }

    function pick(list) {
        return list[Math.floor(Math.random() * list.length)];
    }

    function personName(country, used) {
        let name;
        do {
            name = country.names ? pick(country.names) : `${pick(country.firstNames)} ${pick(country.lastNames)}`;
        } while (used.includes(name));
        used.push(name);
        return name;
    }

    // a company name no registration nor vendor uses yet, from the server
    async function demoCompany(code) {
        try {
            const response = await fetch('/supplies/register/demo-company', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ jsonrpc: '2.0', method: 'call', params: { country_code: code } }),
            });
            const company = (await response.json()).result;
            if (company && company.name) {
                return [company.name, company.street, company.city, company.country_id];
            }
        } catch {
            // fall back below
        }
        return [...COUNTRIES[code].company, null];
    }

    // the form's Country: by id (from the server), else by name
    function setCountry(form, countryId, label) {
        const select = form.querySelector('select[name="country_id"]');
        if (!select) {
            return;
        }
        const option = [...select.options].find((o) => countryId && o.value === String(countryId))
            || [...select.options].find((o) => o.text.trim() === label);
        if (option) {
            select.value = option.value;
            select.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }

    async function fillDemoData(form, code) {
        const country = COUNTRIES[code];
        const [company, street, city, countryId] = await demoCompany(code);
        const initials = company.split(' ').slice(0, 2).map((w) => w[0]).join('');
        const domain = company.split(' ').slice(0, 2).join('-').toLowerCase().replace(/[^a-z-]/g, '')
            + `.example.${country.domain}`;
        const people = [];
        const primary = personName(country, people);
        const finance = personName(country, people);
        const [bankName, swift] = pick(country.banks);
        const [primaryPhone, financePhone] = country.phones();
        const values = {
            company_name: company,
            street: street,
            street2: city,
            trade_license_number: 'TL' + randomDigits(8),
            vat: randomDigits(16),
            commencement_date: isoDate(-365 * 5),
            expiry_date: isoDate(365 * 2),
            bank_name: bankName,
            swift_code: swift,
            iban: country.iban(),
            branch_address: `${city} Branch`,
            acc_number: country.accNumber(),
            acc_holder_name: company,
            certification_name: 'ISO 9001:2015',
            certificate_number: 'QMS-' + randomDigits(6),
            certifying_body: country.certifyingBody,
            certification_award_date: isoDate(-400),
            certification_expiry_date: isoDate(700),
            signatory_name: primary,
            authorized_signatory_name: country.signatoryTitle,
        };
        const contacts = [
            [primary, primary.split(' ')[0].toLowerCase(), primaryPhone],
            [finance, 'accounts', financePhone],
        ];
        contacts.forEach(([name, mailbox, phone], i) => {
            const n = i + 1;
            values[`contact_${n}_name`] = name;
            values[`contact_${n}_email`] = `${mailbox}@${domain}`;
            values[`contact_${n}_phone`] = phone;
            values[`contact_${n}_address`] = `${street}, ${city}`;
        });
        for (const [name, value] of Object.entries(values)) {
            setValue(form, name, value);
        }
        setCountry(form, countryId, country.label);
        pickOption(form, 'company_category_type', 'limited');
        pickOption(form, 'product_category_id', 'raw');

        for (const input of form.querySelectorAll('input[type="file"]')) {
            const name = input.getAttribute('name');
            const accept = input.getAttribute('accept') || '';
            if (name === 'image_1920') {
                setFile(input, await samplePng(initials, 'logo.png', false));
            } else if (name === 'company_stamp') {
                setFile(input, await samplePng(initials, 'stamp.png', true));
            } else if (accept.includes('pdf')) {
                const label = name.replace(/_doc$/, '').replace(/_/g, ' ');
                setFile(input, samplePdf(label.charAt(0).toUpperCase() + label.slice(1)));
            }
        }
        const declaration = form.querySelector('#declarationCheckbox');
        if (declaration) {
            declaration.checked = true;
            declaration.dispatchEvent(new Event('change', { bubbles: true }));
        }
    }

    function init() {
        const container = document.getElementById('registration_form_container');
        if (!container || new URLSearchParams(window.location.search).get('demo') !== '1') {
            return;
        }
        const bar = document.createElement('div');
        bar.className = 'alert alert-warning d-flex justify-content-between align-items-center rounded-0 mb-0';
        bar.innerHTML = '<span><strong>Demo</strong>: fill the whole form with a sample supplier of the country '
            + 'chosen, and documents.</span>';
        const controls = document.createElement('div');
        controls.className = 'd-flex align-items-center gap-2';
        const select = document.createElement('select');
        select.id = 'vendorbid_demo_country';
        select.className = 'form-select form-select-sm w-auto';
        select.title = "The demo supplier's country of origin";
        select.add(new Option('Country of origin...', ''));
        for (const [code, country] of Object.entries(COUNTRIES)) {
            select.add(new Option(country.label, code));
        }
        select.addEventListener('change', () => {
            select.classList.remove('is-invalid');
            button.textContent = 'Fill demo data';
        });
        const button = document.createElement('button');
        button.type = 'button';
        button.id = 'vendorbid_demo_fill';
        button.className = 'btn btn-sm btn-primary';
        button.textContent = 'Fill demo data';
        button.addEventListener('click', async () => {
            if (!select.value) {  // ask the country first
                select.classList.add('is-invalid');
                select.focus();
                try {
                    select.showPicker?.();
                } catch {
                    // the focus and the red border are enough
                }
                return;
            }
            button.disabled = true;
            await fillDemoData(container, select.value);
            button.textContent = `Filled (${COUNTRIES[select.value].label}): fill again`;
            button.disabled = false;
        });
        controls.append(select, button);
        bar.appendChild(controls);
        container.prepend(bar);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
