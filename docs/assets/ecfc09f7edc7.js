
    (function() {
        var toggleBtn = document.getElementById('theme-toggle');
        var toggleIcon = document.getElementById('theme-toggle-icon');
        var toggleLabel = document.getElementById('theme-toggle-label');

        function updateToggleUI(theme) {
            if (theme === 'dark') {
                if (toggleIcon) toggleIcon.textContent = '☀️';
                if (toggleLabel) toggleLabel.textContent = 'Light';
                if (toggleBtn) {
                    toggleBtn.setAttribute('title', 'Switch to light mode');
                    toggleBtn.setAttribute('aria-label', 'Switch to light mode');
                }
            } else {
                if (toggleIcon) toggleIcon.textContent = '🌙';
                if (toggleLabel) toggleLabel.textContent = 'Dark';
                if (toggleBtn) {
                    toggleBtn.setAttribute('title', 'Switch to dark mode');
                    toggleBtn.setAttribute('aria-label', 'Switch to dark mode');
                }
            }
        }

        var currentTheme = document.documentElement.getAttribute('data-theme') || 'light';
        updateToggleUI(currentTheme);

        if (toggleBtn) {
            toggleBtn.addEventListener('click', function() {
                var current = document.documentElement.getAttribute('data-theme') || 'light';
                var next = current === 'dark' ? 'light' : 'dark';
                document.documentElement.setAttribute('data-theme', next);
                try {
                    localStorage.setItem('theme', next);
                } catch (e) {}
                updateToggleUI(next);
            });
        }
    })();
