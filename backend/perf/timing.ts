/**
 * QR-016 in-page timer, injected with `page.addInitScript(installTimer)` so it
 * runs inside the page before the app loads. Both timestamps come from the
 * page's own clock, so the driver's (Playwright's) own delays never count.
 *
 * One action at a time: the driver arms the timer on the button it is about to
 * click, naming the change that counts as the visual response.
 *
 *   start  the click event's `timeStamp`: when the browser registered the
 *          click, so input delay before the handler runs is included
 *   end    `performance.now()` in the first animation frame in which the
 *          expected change is in the DOM: after React has committed it, just
 *          before that frame is painted (the paint itself is not included)
 *
 * The function is serialised into the page, so it must not use anything
 * defined outside its own body.
 */

export type ResponseKind = 'chipText' | 'buttonShown' | 'buttonEnabled';

export interface Timing {
    status: 'ok' | 'timeout' | 'no-click';
    durationMs: number | null;
    /** Summed duration of the /api/ requests made between the click and the response. */
    apiMs: number | null;
    apiRequests: number;
}

export interface Qr016Timer {
    arm(target: Element, kind: ResponseKind, text: string): void;
    result(timeoutMs: number): Promise<Timing>;
}

declare global {
    interface Window {
        __qr016: Qr016Timer;
    }
}

export function installTimer(): void {
    const visibleButton = (text: string): HTMLButtonElement | null =>
        Array.from(document.querySelectorAll('button')).find(
            (button) => button.offsetParent !== null && (button.textContent ?? '').includes(text),
        ) ?? null;

    const responses: Record<ResponseKind, (target: Element, text: string) => boolean> = {
        // The clicked drum button's chip reads `text`, e.g. "6 launches".
        chipText: (target, text) => target.querySelector('.MuiChip-label')?.textContent === text,
        // A button containing `text` is on screen.
        buttonShown: (_target, text) => visibleButton(text) !== null,
        // A button containing `text` is on screen and enabled.
        buttonEnabled: (_target, text) => {
            const button = visibleButton(text);
            return button !== null && !button.disabled;
        },
    };

    let armed: {
        target: Element;
        responded: () => boolean;
        clickTs: number | null;
        endTs: number | null;
    } | null = null;

    const watchFrames = () => {
        const current = armed;
        if (!current || current.endTs !== null) return;
        if (current.responded()) current.endTs = performance.now();
        else requestAnimationFrame(watchFrames);
    };

    window.addEventListener('click', (event) => {
        if (armed && armed.clickTs === null && armed.target.contains(event.target as Node)) {
            armed.clickTs = event.timeStamp;
            requestAnimationFrame(watchFrames);
        }
    }, true);

    performance.setResourceTimingBufferSize(1000);

    const apiTime = (from: number, to: number) => {
        const calls = performance.getEntriesByType('resource').filter(
            (entry) => entry.startTime >= from && entry.startTime <= to
                && new URL(entry.name).pathname.startsWith('/api/'),
        );
        return {
            apiMs: calls.length ? calls.reduce((sum, entry) => sum + entry.duration, 0) : null,
            apiRequests: calls.length,
        };
    };

    window.__qr016 = {
        arm(target, kind, text) {
            const responded = () => responses[kind](target, text);
            if (responded()) {
                // Would time nothing and report a fast pass.
                throw new Error(`QR-016 timer: the response (${kind} "${text}") is already on screen before the click`);
            }
            performance.clearResourceTimings();
            armed = {target, responded, clickTs: null, endTs: null};
        },
        result(timeoutMs) {
            const current = armed;
            if (!current) return Promise.reject(new Error('QR-016 timer: not armed'));
            return new Promise((resolve) => {
                const started = performance.now();
                const poll = () => {
                    if (current.clickTs !== null && current.endTs !== null) {
                        armed = null;
                        resolve({
                            status: 'ok',
                            durationMs: current.endTs - current.clickTs,
                            ...apiTime(current.clickTs, current.endTs),
                        });
                    } else if (performance.now() - started > timeoutMs) {
                        armed = null;
                        resolve({
                            status: current.clickTs === null ? 'no-click' : 'timeout',
                            durationMs: null,
                            apiMs: null,
                            apiRequests: 0,
                        });
                    } else {
                        setTimeout(poll, 20);
                    }
                };
                poll();
            });
        },
    };
}
