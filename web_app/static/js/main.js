// Common frontend helpers for all pages.
const FinanceApp = {
    showNotification(message, type = 'info') {
        const alertClass = {
            success: 'alert-success',
            error: 'alert-danger',
            warning: 'alert-warning',
            info: 'alert-info',
        };

        const container = document.createElement('div');
        container.className = `alert ${alertClass[type] || alertClass.info} notification`;
        container.innerHTML = `
            <div class="d-flex justify-content-between align-items-center">
                <span>${message}</span>
                <button type="button" class="btn-close" aria-label="关闭"></button>
            </div>
        `;

        const closeBtn = container.querySelector('.btn-close');
        if (closeBtn) {
            closeBtn.addEventListener('click', () => container.remove());
        }

        document.body.appendChild(container);
        setTimeout(() => container.remove(), 3000);
    },

    formatCurrency(amount, currency = '') {
        const val = Number(amount || 0);
        const num = Number.isFinite(val) ? val.toFixed(2) : '0.00';
        return currency ? `${currency} ${num}` : num;
    },

    formatDate(dateString) {
        if (!dateString) return '';
        const date = new Date(dateString);
        if (Number.isNaN(date.getTime())) return '';
        return date.toLocaleDateString('zh-CN');
    },
};

window.FinanceApp = FinanceApp;

// Light-weight required-field validation style.
document.addEventListener('DOMContentLoaded', () => {
    const forms = document.querySelectorAll('form');
    forms.forEach((form) => {
        form.addEventListener('submit', () => {
            const requiredFields = form.querySelectorAll('input[required], select[required], textarea[required]');
            requiredFields.forEach((field) => {
                if (!String(field.value || '').trim()) {
                    field.classList.add('is-invalid');
                } else {
                    field.classList.remove('is-invalid');
                }
            });
        });
    });
});
