// flash-autodismiss.js: Auto-fade flash banners after ~5s, dismissible manually, pause on hover

document.addEventListener('DOMContentLoaded', () => {
    const flashMessages = document.querySelectorAll('[role="alert"]');

    flashMessages.forEach(flash => {
        let timeoutId = null;
        let remainingTime = 5000;
        let startTime = Date.now();

        // Add manual dismiss button if none exists
        if (!flash.querySelector('.flash-dismiss-btn')) {
            const dismissBtn = document.createElement('button');
            dismissBtn.type = 'button';
            dismissBtn.className = 'flash-dismiss-btn ml-auto -mr-1 -mt-1 p-1 text-slate-400 hover:text-slate-700 rounded transition';
            dismissBtn.title = 'Dismiss message';
            dismissBtn.innerHTML = `
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
                </svg>
            `;
            dismissBtn.addEventListener('click', () => {
                dismissFlash(flash);
            });
            flash.appendChild(dismissBtn);
        }

        function dismissFlash(el) {
            el.style.transition = 'opacity 0.4s ease-out, transform 0.4s ease-out, max-height 0.4s ease-out';
            el.style.opacity = '0';
            el.style.transform = 'translateY(-6px)';
            setTimeout(() => {
                el.remove();
            }, 400);
        }

        function startTimer() {
            startTime = Date.now();
            timeoutId = setTimeout(() => {
                dismissFlash(flash);
            }, remainingTime);
        }

        function pauseTimer() {
            if (timeoutId) {
                clearTimeout(timeoutId);
                timeoutId = null;
                const elapsed = Date.now() - startTime;
                remainingTime = Math.max(1000, remainingTime - elapsed);
            }
        }

        flash.addEventListener('mouseenter', pauseTimer);
        flash.addEventListener('mouseleave', startTimer);

        startTimer();
    });
});
