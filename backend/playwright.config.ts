/**
 * Playwright, used only for the QR-016 timing driver (perf/), not in CI: it
 * needs a session saved by hand (`npm run perf:login`). See perf/qr016.spec.ts.
 */
import {defineConfig, devices} from '@playwright/test';
import type {ProfileName} from './perf/qr016-report';

const phone = {
    ...devices['Pixel 7'],
    channel: 'chrome', // the installed Google Chrome, not a Playwright browser download
    storageState: process.env.QR016_STORAGE ?? '.auth/benchmarking.json',
};

export default defineConfig<{ qr016Profile: ProfileName }>({
    testDir: './perf',
    outputDir: './test-results',
    reporter: 'list',
    workers: 1,
    expect: {timeout: 20_000},
    use: {
        baseURL: process.env.QR016_BASE_URL ?? 'https://vikingwinch-benchmarking.up.railway.app',
        // No tracing or video: recording them during a run would slow the page being timed.
        trace: 'off',
        video: 'off',
        screenshot: 'only-on-failure',
    },
    projects: [
        {name: 'report', testMatch: /qr016-report\.spec\.ts$/},
        {name: 'normal', testMatch: /\/qr016\.spec\.ts$/, use: {...phone, qr016Profile: 'normal'}},
        {name: 'throttled', testMatch: /\/qr016\.spec\.ts$/, use: {...phone, qr016Profile: 'lighthouse-mobile'}},
    ],
});
