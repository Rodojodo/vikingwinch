/** Checks of the QR-016 statistics, so a wrong p95 can't pass a run. No browser needed. */
import {expect, test} from '@playwright/test';
import {mulberry32, nearestRank, p95BoundRank, type Row, summarise, summaryMarkdown, withinLimit} from './qr016-report';

const row = (action: Row['action'], durationMs: number | null, status: Row['status'] = 'ok'): Row => ({
    seq: 0, at: '', action, drum: '', status, durationMs, apiMs: null, apiRequests: 0,
});

test('nearest-rank p95 of 1..100 is 95, and of 1..59 is 57', () => {
    const range = (n: number) => Array.from({length: n}, (_, i) => i + 1);
    expect(nearestRank(range(100), 0.95)).toBe(95);
    expect(nearestRank(range(59), 0.95)).toBe(57);
    expect(nearestRank([42], 0.95)).toBe(42);
    expect(() => nearestRank([], 0.95)).toThrow();
});

test('95% bound on p95: none below 59 timings, the max at 59, below the max with more', () => {
    // Ranks checked against the exact binomial CDF (Python math.comb).
    expect(p95BoundRank(20)).toBeNull();
    expect(p95BoundRank(58)).toBeNull();
    expect(p95BoundRank(59)).toBe(59);
    expect(p95BoundRank(100)).toBe(99);
    expect(p95BoundRank(441)).toBe(427);
    expect(p95BoundRank(539)).toBe(521);
    expect(p95BoundRank(1000)).toBe(962);
});

test('limits: local is inclusive at 100 ms, API is strict at 1000 ms', () => {
    expect(withinLimit('local', 100)).toBe(true);
    expect(withinLimit('local', 100.1)).toBe(false);
    expect(withinLimit('api', 999.9)).toBe(true);
    expect(withinLimit('api', 1000)).toBe(false);
});

test('summary sorts timings before taking p95, and judges against the action class', () => {
    const launches = [900, 100, 300, 200, 1200].map((ms) => row('launch', ms));
    const [launch] = summarise(launches).filter((s) => s.action === 'launch');
    expect(launch).toMatchObject({n: 5, median: 300, p95: 1200, max: 1200, p95Within: false, bound: null, boundWithin: null});

    const retrieves = [10, 20, 30].map((ms) => row('retrieve', ms));
    const [retrieve] = summarise(retrieves).filter((s) => s.action === 'retrieve');
    expect(retrieve).toMatchObject({cls: 'local', p95: 30, p95Within: true});
});

test('a timing with no response counts as over the limit, not as missing', () => {
    const rows = [row('di_sign', 200), row('di_sign', null, 'timeout')];
    const [di] = summarise(rows).filter((s) => s.action === 'di_sign');
    expect(di).toMatchObject({n: 2, failed: 1, p95: Infinity, max: Infinity, p95Within: false});
    expect(summaryMarkdown({
        runId: 'x', date: '', site: '', bundle: '', browser: '', viewport: '', profile: 'normal',
        seed: 1, target: 59, stopped: '',
    }, rows)).toContain('no response');
});

test('the bound is taken from the sorted timings, so one slow outlier in 100 does not fail it', () => {
    const rows = [...Array.from({length: 99}, (_, i) => row('launch', 300 + i)), row('launch', 5000)];
    const [launch] = summarise(rows).filter((s) => s.action === 'launch');
    // Rank 99 of 100: the slowest but one.
    expect(launch).toMatchObject({n: 100, bound: 398, max: 5000, boundWithin: true});
});

test('the same seed gives the same sequence of actions', () => {
    const a = mulberry32(42);
    const b = mulberry32(42);
    const seqA = Array.from({length: 5}, a);
    expect(Array.from({length: 5}, b)).toEqual(seqA);
    expect(seqA.every((x) => x >= 0 && x < 1)).toBe(true);
});
