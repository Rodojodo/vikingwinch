/**
 * QR-016 driver (test-plan §3): random actions on the benchmarking site,
 * weighted by the operational profile, each timed from click to visual
 * response inside the page (`timing.ts`).
 *
 * From backend/, signed in once with `npm run perf:login`:
 *
 *   npm run perf:qr016              # normal network and CPU
 *   npm run perf:qr016:throttled    # Lighthouse mobile throttling
 *
 * Environment: QR016_SAMPLES (timings per required action, default 59),
 * QR016_SEED (repeat a run), QR016_BASE_URL, QR016_STORAGE, QR016_OUT.
 *
 * It resets the testvgs day on the site (DEV ONLY RESET DAY) at the start and
 * before every new DI, so it must only run against a test environment.
 * Results go to docs/testing/results/qr016/<run id>/: timings.csv, written as
 * it goes, and summary.md, written at the end even if the run stops early.
 */
import {expect, type Locator, type Page, test as base} from '@playwright/test';
import {appendFileSync, mkdirSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {installTimer, type ResponseKind} from './timing';
import {
    type ActionName,
    CSV_HEADER,
    mulberry32,
    P_LAUNCH,
    type ProfileName,
    PROFILES,
    REQUIRED_ACTIONS,
    type Row,
    summaryMarkdown,
    toCsvRow,
} from './qr016-report';

const test = base.extend<{ qr016Profile: ProfileName }>({
    qr016Profile: ['normal', {option: true}],
});

const WINCH = 'Winch 101';
const RESPONSE_TIMEOUT_MS = 30_000;

/** Requests that pay the profile's added latency: the app's API and Clerk's token calls. */
const DELAYED_REQUESTS = ['*/api/*', '*.clerk.accounts.dev/*'];

async function applyProfile(page: Page, name: ProfileName): Promise<void> {
    const profile = PROFILES[name];
    if (!profile.network && !profile.cpuSlowdown) return;
    // The session stays attached for the whole run; all of this lasts across reloads.
    const cdp = await page.context().newCDPSession(page);
    if (profile.network) {
        const {addedLatencyMs, downloadKbps, uploadKbps} = profile.network;
        const bytesPerSecond = (kbps: number) => (kbps * 1024) / 8;
        await cdp.send('Network.enable');
        await cdp.send('Network.emulateNetworkConditions', {
            offline: false,
            latency: 0, // a minimum, not an addition: see Profile.network
            downloadThroughput: bytesPerSecond(downloadKbps),
            uploadThroughput: bytesPerSecond(uploadKbps),
        });
        // Hold each matching request for addedLatencyMs before it is sent. Unlike
        // page.route, this leaves the HTTP cache on, so reloads stay realistic.
        await cdp.send('Fetch.enable', {
            patterns: DELAYED_REQUESTS.map((urlPattern) => ({urlPattern, requestStage: 'Request' as const})),
        });
        cdp.on('Fetch.requestPaused', ({requestId}) => {
            setTimeout(() => cdp.send('Fetch.continueRequest', {requestId}).catch(() => undefined), addedLatencyMs);
        });
    }
    if (profile.cpuSlowdown) {
        await cdp.send('Emulation.setCPUThrottlingRate', {rate: profile.cpuSlowdown});
    }
}

test('QR-016: random actions on the operational profile, timed click to response', async ({page, browser, baseURL, qr016Profile}) => {
    test.setTimeout(0); // a full run takes tens of minutes

    const target = Number(process.env.QR016_SAMPLES ?? 59);
    const seed = Number(process.env.QR016_SEED ?? Date.now() % 2 ** 31);
    const random = mulberry32(seed);
    const runId = `${new Date().toISOString().slice(0, 19).replace(/:/g, '')}-${qr016Profile}`;
    const outDir = path.resolve(process.env.QR016_OUT ?? path.join(__dirname, '../../docs/testing/results/qr016'), runId);
    const csvPath = path.join(outDir, 'timings.csv');
    mkdirSync(outDir, {recursive: true});
    writeFileSync(csvPath, CSV_HEADER);

    const rows: Row[] = [];
    const count = (action: ActionName) => rows.filter((row) => row.action === action).length;
    let stopped = 'completed';

    await page.addInitScript(installTimer);
    await applyProfile(page, qr016Profile);
    await page.goto('/');
    const resetButton = page.getByRole('button', {name: 'DEV ONLY RESET DAY'});
    await expect(resetButton, 'Not signed in, or the session has expired: run `npm run perf:login`').toBeVisible({timeout: 60_000});

    /** Click `button` and time it until `kind`/`text` describes what is on screen. */
    async function timed(action: ActionName, button: Locator, kind: ResponseKind, text: string, drum = ''): Promise<void> {
        await expect(button).toBeEnabled();
        await button.evaluate((el, args) => window.__qr016.arm(el, args.kind, args.text), {kind, text});
        await button.click();
        const timing = await page.evaluate((ms) => window.__qr016.result(ms), RESPONSE_TIMEOUT_MS);
        const row: Row = {seq: rows.length + 1, at: new Date().toISOString(), action, drum, ...timing};
        rows.push(row);
        appendFileSync(csvPath, toCsvRow(row));
        if (timing.status !== 'ok') {
            throw new Error(`${action}: ${timing.status} (no response within ${RESPONSE_TIMEOUT_MS} ms)`);
        }
    }

    /** Reset the day, then time the start-of-day actions up to the drum buttons. */
    async function newDay(): Promise<void> {
        page.once('dialog', (dialog) => dialog.accept());
        await resetButton.click();
        await expect(page.getByText(/^Reset \d+ winches/)).toBeVisible();
        await page.reload();
        await page.getByRole('button', {name: new RegExp(`^${WINCH}`)}).click();
        await timed('retrieve', page.getByRole('button', {name: 'Retrieve data from cloud'}), 'buttonEnabled', 'Sign DI');
        await timed('di_sign', page.getByRole('button', {name: 'Sign DI', exact: true}), 'buttonShown', 'Sign on to winch');
        await timed('sign_on', page.getByRole('button', {name: /Sign on to winch/}), 'buttonShown', 'Sign Cable Check');
        await timed('cable_check', page.getByRole('button', {name: 'Sign Cable Check'}), 'buttonShown', 'Left Drum');
    }

    /** Launch on a free drum: they alternate, and both pause briefly once level. */
    async function launch(): Promise<void> {
        const drums = {
            left: page.getByRole('button', {name: /^Left Drum/}),
            right: page.getByRole('button', {name: /^Right Drum/}),
        };
        let free: Array<keyof typeof drums> = [];
        await expect.poll(async () => {
            free = [];
            for (const side of ['left', 'right'] as const) {
                if (await drums[side].isEnabled()) free.push(side);
            }
            return free.length;
        }).toBeGreaterThan(0);
        const side = free.length === 2 ? (random() < 0.5 ? 'left' : 'right') : free[0];
        const chip = (await drums[side].locator('.MuiChip-label').textContent()) ?? '';
        const launches = Number.parseInt(chip, 10);
        expect(launches, `drum chip text "${chip}"`).not.toBeNaN();
        await timed('launch', drums[side], 'chipText', `${launches + 1} launches`, side);
    }

    const enough = () => REQUIRED_ACTIONS.every((action) => count(action) >= target);
    const maxActions = target * 60; // about 11 per new day are expected; this only stops a runaway loop

    try {
        await newDay();
        while (!enough()) {
            if (rows.length > maxActions) throw new Error(`stopped after ${rows.length} actions without reaching the target`);
            if (random() < P_LAUNCH) await launch();
            else await newDay();
            if (rows.length % 50 === 0) {
                console.log(`[qr016] ${rows.length} timings: ${REQUIRED_ACTIONS.map((a) => `${a} ${count(a)}`).join(', ')}`);
            }
        }
    } catch (error) {
        stopped = `stopped early after ${rows.length} timings: ${(error as Error).message.split('\n')[0]}`;
        throw error;
    } finally {
        const bundle = await page.locator('script[type="module"][src]').first().getAttribute('src').catch(() => null);
        const viewport = page.viewportSize();
        writeFileSync(path.join(outDir, 'summary.md'), summaryMarkdown({
            runId,
            date: new Date().toISOString(),
            site: baseURL ?? '',
            bundle: bundle ?? 'unknown',
            browser: `Chrome ${browser.version()}`,
            viewport: viewport ? `Pixel 7 emulation, ${viewport.width}×${viewport.height}, touch` : 'unknown viewport',
            profile: qr016Profile,
            seed,
            target,
            stopped,
        }, rows));
        console.log(`[qr016] ${rows.length} timings written to ${outDir}`);
    }
});
