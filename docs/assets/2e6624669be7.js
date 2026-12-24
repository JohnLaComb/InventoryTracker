
    (function() {
        var mobileToggle = document.getElementById('mobile-menu-btn');
        var nav = document.getElementById('site-nav');

        // Mobile drawer toggle
        if (mobileToggle && nav) {
            mobileToggle.addEventListener('click', function(e) {
                e.stopPropagation();
                var isExpanded = mobileToggle.getAttribute('aria-expanded') === 'true';
                var nextExpanded = !isExpanded;
                mobileToggle.setAttribute('aria-expanded', nextExpanded);
                nav.classList.toggle('is-open');

                if (nextExpanded) {
                    window.scrollTo(0, 0);
                    document.documentElement.scrollTop = 0;
                    document.body.scrollTop = 0;
                }
            });

            // Close drawer when clicking outside
            document.addEventListener('click', function(e) {
                if (nav.classList.contains('is-open') && !nav.contains(e.target) && !mobileToggle.contains(e.target)) {
                    nav.classList.remove('is-open');
                    mobileToggle.setAttribute('aria-expanded', 'false');
                }
            });

            // Close drawer on Escape key press
            document.addEventListener('keydown', function(e) {
                if (e.key === 'Escape' && nav.classList.contains('is-open')) {
                    nav.classList.remove('is-open');
                    mobileToggle.setAttribute('aria-expanded', 'false');
                    mobileToggle.focus();
                }
            });
        }

        // Expandable / Collapsible Navigation Groups (Desktop dropdown + Mobile accordion)
        var dropdownToggles = document.querySelectorAll('.nav-dropdown-toggle');

        function isMobileView() {
            return window.innerWidth <= 768;
        }

        function closeAllDesktopDropdowns(exceptGroup) {
            document.querySelectorAll('.nav-dropdown').forEach(function(group) {
                if (group !== exceptGroup) {
                    group.classList.remove('is-open');
                    var toggle = group.querySelector('.nav-dropdown-toggle');
                    if (toggle) {
                        toggle.setAttribute('aria-expanded', 'false');
                    }
                }
            });
        }

        dropdownToggles.forEach(function(toggle) {
            toggle.addEventListener('click', function(e) {
                e.preventDefault();
                e.stopPropagation();
                var group = toggle.closest('.nav-dropdown');
                if (!group) return;

                if (isMobileView()) {
                    // Mobile Accordion: toggle is-expanded
                    var isExpanded = group.classList.contains('is-expanded');
                    if (isExpanded) {
                        group.classList.remove('is-expanded');
                        toggle.setAttribute('aria-expanded', 'false');
                    } else {
                        group.classList.add('is-expanded');
                        toggle.setAttribute('aria-expanded', 'true');
                    }
                } else {
                    // Desktop Dropdown: toggle is-open
                    var isOpen = group.classList.contains('is-open');
                    if (isOpen) {
                        group.classList.remove('is-open');
                        toggle.setAttribute('aria-expanded', 'false');
                    } else {
                        closeAllDesktopDropdowns(group);
                        group.classList.add('is-open');
                        toggle.setAttribute('aria-expanded', 'true');
                    }
                }
            });
        });

        // Close desktop dropdowns when clicking outside
        document.addEventListener('click', function(e) {
            if (!isMobileView()) {
                if (!e.target.closest('.nav-dropdown')) {
                    closeAllDesktopDropdowns(null);
                }
            }
        });

        // Close desktop dropdowns on Escape key
        document.addEventListener('keydown', function(e) {
            if (e.key === 'Escape' && !isMobileView()) {
                closeAllDesktopDropdowns(null);
            }
        });

        // Close mobile drawer when clicking a navigation destination link
        var destinationLinks = document.querySelectorAll('.nav-link, .nav-sub-link');
        destinationLinks.forEach(function(link) {
            link.addEventListener('click', function() {
                if (isMobileView() && nav && nav.classList.contains('is-open')) {
                    nav.classList.remove('is-open');
                    if (mobileToggle) {
                        mobileToggle.setAttribute('aria-expanded', 'false');
                    }
                }
            });
        });
    })();
