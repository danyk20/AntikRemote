// Loaded in the dedicated tab before ANTIK creates its player.
(() => {
    if (window !== window.top || location.origin !== "https://webtv.sk" || window.antikRemoteAudio) return;

    const key = "antikRemote.audio.v1";
    const onTV = () => location.pathname.startsWith("/tv/");
    const video = () => Array.from(document.querySelectorAll("video"))
        .find(element => element.getClientRects().length > 0);
    const read = media => ({
        volume: Math.round(media.volume * 100),
        muted: media.muted,
    });

    function apply(media, settings) {
        // Apply mute before raising volume, and set the level before unmuting.
        if (settings.muted) media.muted = true;
        media.volume = settings.volume / 100;
        if (!settings.muted) media.muted = false;
    }

    function restore(media) {
        const saved = sessionStorage.getItem(key);
        if (saved && onTV()) apply(media, JSON.parse(saved));
    }

    // Also covers guide clicks and players replaced within the same document.
    document.addEventListener("loadedmetadata", event => {
        if (event.target instanceof HTMLVideoElement) restore(event.target);
    }, true);
    const current = video();
    if (current && current.readyState >= 1) restore(current);

    window.antikRemoteAudio = {
        change(command, expectedPath) {
            const media = video();
            const active = document.querySelector('a[aria-current="page"][href^="/tv/"]');
            if (!media || location.pathname !== expectedPath || active?.pathname !== expectedPath)
                return null;
            const settings = read(media);
            if (command.volume !== undefined) settings.volume = command.volume;
            if (command.delta !== undefined)
                settings.volume = Math.min(100, Math.max(0, settings.volume + command.delta));
            if (command.muted !== undefined) settings.muted = command.muted;
            apply(media, settings);
            const observed = read(media);
            sessionStorage.setItem(key, JSON.stringify(observed));
            return observed;
        },
    };
})();
