// Keep the fullscreen element alive while ANTIK replaces the channel player.
path => {
    if (location.origin !== "https://webtv.sk" || location.pathname !== path) return false;
    const root = document.documentElement;
    if (!root.requestFullscreen || !document.fullscreenEnabled) return false;
    if (!document.getElementById("antik-remote-fullscreen-style")) {
        root.setAttribute("data-antik-remote-fullscreen", "");
        const style = document.createElement("style");
        style.id = "antik-remote-fullscreen-style";
        style.textContent = `
            html[data-antik-remote-fullscreen]:fullscreen {
                background: black;
            }
            html[data-antik-remote-fullscreen]:fullscreen header:not(:has(video)),
            html[data-antik-remote-fullscreen]:fullscreen [class*="bg-nav-dark"]:not(:has(video)) {
                display: none !important;
            }
            html[data-antik-remote-fullscreen]:fullscreen .player {
                will-change: auto !important;
                transform: none !important;
                overflow: visible !important;
            }
            html[data-antik-remote-fullscreen]:fullscreen .player .plyr {
                position: fixed !important;
                inset: 0;
                width: 100%;
                height: 100%;
                z-index: 2147483647;
                background: black;
                visibility: visible;
            }
            html[data-antik-remote-fullscreen]:fullscreen .player .plyr__video-wrapper,
            html[data-antik-remote-fullscreen]:fullscreen .player .plyr video {
                width: 100%;
                height: 100%;
                max-height: none !important;
                object-fit: contain;
            }
        `;
        document.head.append(style);
        document.addEventListener("fullscreenchange", () => {
            if (document.fullscreenElement !== root) root.removeAttribute("data-antik-remote-fullscreen");
        });
        document.addEventListener("click", event => {
            const button = event.target.closest('.plyr [data-plyr="fullscreen"], .player [aria-label="Celá obrazovka"]');
            if (!event.isTrusted || !button) return;
            if (document.fullscreenElement === root) {
                event.stopImmediatePropagation();
                document.exitFullscreen().catch(() => {});
            } else if (root.dataset.antikFullscreenPath === location.pathname) {
                delete root.dataset.antikFullscreenPath;
                event.stopImmediatePropagation();
                root.requestFullscreen().catch(() => {});
            }
        }, true);
    }
    root.dataset.antikFullscreenPath = path;
    root.setAttribute("data-antik-remote-fullscreen", "");
    return true;
}
