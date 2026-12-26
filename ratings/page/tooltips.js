(function () {
    const headerSelector = '#ratings_table th.ratings-impact-column';
    let activeHeader;
    let activeTooltip;

    function hide() {
        if (activeTooltip) activeTooltip.hidePopover();
        activeHeader = activeTooltip = undefined;
    }

    function position() {
        if (!activeHeader) return;
        if (!activeHeader.isConnected) {
            hide();
            return;
        }
        const header = activeHeader.getBoundingClientRect();
        const card = activeHeader.closest('.triton-table-card').getBoundingClientRect();
        if (!header.width || header.right <= card.left || header.left >= card.right || header.bottom <= card.top) {
            hide();
            return;
        }
        const { width, height } = activeTooltip.getBoundingClientRect();
        const center = (header.left + header.right) / 2;
        const left = Math.max(8, Math.min(center - width / 2, document.documentElement.clientWidth - width - 8));
        const above = header.top - height - 8;
        activeTooltip.style.left = `${left}px`;
        activeTooltip.style.top = `${above >= 8 ? above : header.bottom + 8}px`;
    }

    function show(event) {
        const header = event.target.closest(headerSelector);
        if (!header || header === activeHeader) return;
        const button = header.querySelector('button[aria-describedby]');
        const tooltip = document.getElementById(button.getAttribute('aria-describedby'));
        if (!tooltip?.showPopover) return;
        hide();
        activeHeader = header;
        activeTooltip = tooltip;
        tooltip.showPopover();
        position();
    }

    function leave(event) {
        if (activeHeader?.contains(event.target) && !activeHeader.contains(event.relatedTarget)) hide();
    }

    document.addEventListener('pointerover', show);
    document.addEventListener('pointerout', leave);
    document.addEventListener('focusin', show);
    document.addEventListener('focusout', leave);
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape') hide();
    });
    document.addEventListener('click', event => {
        if (event.target.closest('#tab-switcher')) hide();
    });
    document.addEventListener('scroll', position, true);
    window.addEventListener('resize', position);
})();
