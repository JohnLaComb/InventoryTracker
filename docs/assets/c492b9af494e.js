
(function() {
    var overlay = document.getElementById('tutorial-modal-overlay');
    var cardEl = document.getElementById('tutorial-card-el');
    if (!overlay || !cardEl) return;

    var isDemoPath = window.location.pathname === '/demo' || window.location.pathname.startsWith('/demo/');
    var tutorialBaseUrl = isDemoPath ? '/demo/tutorial/' : '/tutorial/';

    var tutSteps = [];
    var currentIndex = 0;
    var currentHighlightEl = null;
    var currentHighlightListener = null;
    var currentOpenedDropdown = null;

    function getCookie(name) {
        var cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            var cookies = document.cookie.split(';');
            for (var i = 0; i < cookies.length; i++) {
                var cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    function clearHighlight() {
        if (currentHighlightEl) {
            currentHighlightEl.classList.remove('tutorial-highlight-target');
            if (currentHighlightListener) {
                currentHighlightEl.removeEventListener('click', currentHighlightListener);
                currentHighlightListener = null;
            }
            currentHighlightEl = null;
        }
        if (currentOpenedDropdown) {
            currentOpenedDropdown.classList.remove('is-open');
            var toggle = currentOpenedDropdown.querySelector('.nav-dropdown-toggle');
            if (toggle) toggle.setAttribute('aria-expanded', 'false');
            currentOpenedDropdown = null;
        }
    }

    function applyHighlight(selector) {
        clearHighlight();
        if (!selector) return;
        try {
            var el = document.querySelector(selector);
            if (el) {
                el.classList.add('tutorial-highlight-target');
                currentHighlightEl = el;

                // Auto-advance tutorial when user interacts with the requested action element
                currentHighlightListener = function() {
                    if (currentIndex < tutSteps.length - 1) {
                        var nextIdx = currentIndex + 1;
                        renderStep(nextIdx);
                        postUpdate('step', nextIdx + 1);
                    }
                };
                el.addEventListener('click', currentHighlightListener);

                // If highlighting a dropdown button, open its menu cleanly
                var parentDropdown = el.closest('.nav-dropdown');
                if (parentDropdown) {
                    parentDropdown.classList.add('is-open');
                    var toggle = parentDropdown.querySelector('.nav-dropdown-toggle');
                    if (toggle) toggle.setAttribute('aria-expanded', 'true');
                    currentOpenedDropdown = parentDropdown;
                }
            }
        } catch (e) {}
    }

    function renderStep(idx) {
        if (idx < 0 || idx >= tutSteps.length) return;
        currentIndex = idx;
        var s = tutSteps[idx];

        document.getElementById('tut-badge').textContent = s.badge || 'Guide';
        document.getElementById('tut-curr').textContent = s.step || (idx + 1);
        document.getElementById('tut-total').textContent = s.total_steps || tutSteps.length;
        document.getElementById('tut-title').textContent = s.title;
        document.getElementById('tut-desc').textContent = s.description;

        var tipBox = document.getElementById('tut-tip-box');
        var tipText = document.getElementById('tut-tip-text');
        if (s.tip) {
            tipText.textContent = s.tip;
            tipBox.style.display = 'flex';
        } else {
            tipBox.style.display = 'none';
        }

        var pct = Math.round(((idx + 1) / tutSteps.length) * 100);
        document.getElementById('tut-progress-fill').style.width = pct + '%';

        var prevBtn = document.getElementById('tut-btn-prev');
        var nextBtn = document.getElementById('tut-btn-next');
        var finishBtn = document.getElementById('tut-btn-finish');

        prevBtn.disabled = (idx === 0);

        if (idx === tutSteps.length - 1) {
            nextBtn.style.display = 'none';
            finishBtn.style.display = 'inline-flex';
        } else {
            nextBtn.style.display = 'inline-flex';
            finishBtn.style.display = 'none';
        }

        applyHighlight(s.highlight);
    }

    function postUpdate(action, step) {
        var csrftoken = getCookie('csrftoken');
        fetch(tutorialBaseUrl + 'update/', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrftoken,
            },
            body: JSON.stringify({ action: action, step: step }),
        }).catch(function(e) {});
    }

    function closeTutorial(action) {
        clearHighlight();
        overlay.style.display = 'none';
        postUpdate(action, 1);
        currentIndex = 0;
    }

    // Attach button listeners
    document.getElementById('tut-btn-next').addEventListener('click', function() {
        if (currentIndex < tutSteps.length - 1) {
            renderStep(currentIndex + 1);
            postUpdate('step', currentIndex + 1);
        }
    });

    document.getElementById('tut-btn-prev').addEventListener('click', function() {
        if (currentIndex > 0) {
            renderStep(currentIndex - 1);
            postUpdate('step', currentIndex + 1);
        }
    });

    document.getElementById('tut-btn-skip').addEventListener('click', function() {
        closeTutorial('skip');
    });

    document.getElementById('tut-btn-close-x').addEventListener('click', function() {
        closeTutorial('skip');
    });

    document.getElementById('tut-btn-finish').addEventListener('click', function() {
        closeTutorial('finish');
    });

    // Minimize / Expand toggle
    var minBtn = document.getElementById('tut-btn-min');
    minBtn.addEventListener('click', function() {
        var isMin = cardEl.classList.toggle('is-minimized');
        minBtn.innerHTML = isMin ? '&#43;' : '&minus;';
    });

    // Keyboard support: Escape to skip, Left to prev, Right to next
    window.addEventListener('keydown', function(e) {
        if (overlay.style.display === 'none') return;
        if (e.key === 'Escape') {
            closeTutorial('skip');
        } else if (e.key === 'ArrowRight' && !cardEl.classList.contains('is-minimized')) {
            document.getElementById('tut-btn-next').click();
        } else if (e.key === 'ArrowLeft' && !cardEl.classList.contains('is-minimized')) {
            document.getElementById('tut-btn-prev').click();
        }
    });

    // Global tutorial replay triggers
    document.querySelectorAll('.btn-replay-tutorial').forEach(function(btn) {
        btn.addEventListener('click', function(e) {
            e.preventDefault();
            fetch(tutorialBaseUrl + 'reset/', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCookie('csrftoken'),
                }
            }).then(function() {
                return fetch(tutorialBaseUrl + 'status/');
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (data.steps && data.steps.length > 0) {
                    tutSteps = data.steps;
                    cardEl.classList.remove('is-minimized');
                    minBtn.innerHTML = '&minus;';
                    renderStep(0);
                    overlay.style.display = 'flex';
                }
            });
        });
    });

    // Check tutorial status on load
    fetch(tutorialBaseUrl + 'status/')
        .then(function(r) { return r.json(); })
        .then(function(data) {
            if (!data.steps || data.steps.length === 0) return;
            tutSteps = data.steps;

            // Automatically open if not_started or in_progress
            if (data.status === 'not_started' || data.status === 'in_progress') {
                var startStep = Math.max(0, Math.min(data.current_step - 1, data.steps.length - 1));
                renderStep(startStep);
                overlay.style.display = 'flex';
            }
        }).catch(function(e) {});
})();
