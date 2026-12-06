/**
 * QR-016 definitions shared by the driver and its report: the timed actions,
 * the limits from the fit criterion, the run profiles, and the statistics.
 */

export type ActionName = 'launch' | 'retrieve' | 'di_sign' | 'sign_on' | 'cable_check';
export type ActionClass = 'local' | 'api';

export const ACTIONS: Record<ActionName, { button: string; cls: ActionClass; response: string }> = {
    launch: {button: 'Left Drum / Right Drum', cls: 'api', response: "the drum's launch count goes up by one"},
    di_sign: {button: 'Sign DI', cls: 'api', response: 'the sign-on screen appears'},
    sign_on: {button: 'Sign on to winch', cls: 'api', response: 'the Sign Cable Check button appears'},
    cable_check: {button: 'Sign Cable Check', cls: 'api', response: 'the drum buttons appear'},
    // Local once the DI screen has loaded: it fills the fields from data already fetched.
    retrieve: {button: 'Retrieve data from cloud', cls: 'local', response: 'the DI fields fill and Sign DI is enabled'},
};

/** The actions the run keeps going until each has enough timings (strategy §5). */
export const REQUIRED_ACTIONS: ActionName[] = ['launch', 'di_sign', 'retrieve'];

/** QR-016 fit criterion: local interactions ≤ 0.1 s, actions calling the API < 1 s, at p95. */
export const LIMITS: Record<ActionClass, { ms: number; inclusive: boolean; text: string }> = {
    local: {ms: 100, inclusive: true, text: '≤ 100 ms'},
    api: {ms: 1000, inclusive: false, text: '< 1000 ms'},
};

export function withinLimit(cls: ActionClass, ms: number): boolean {
    const limit = LIMITS[cls];
    return limit.inclusive ? ms <= limit.ms : ms < limit.ms;
}

/**
 * Operational profile (strategy §5): about 90% launches, the rest mainly DI
 * signing. A DI can only be signed once a day, so the other 10% starts a new
 * day: reset, retrieve, sign DI, sign on, sign the cable check.
 */
export const P_LAUNCH = 0.9;

export type ProfileName = 'normal' | 'lighthouse-mobile';

export interface Profile {
    description: string;
    /**
     * addedLatencyMs is added to every API and Clerk request, on top of this
     * machine's own network. Chrome's built-in latency setting is a minimum per
     * request, not an addition, so it never slows an API call that already
     * takes longer (about 290 ms here); the driver pauses those requests instead.
     */
    network: { addedLatencyMs: number; downloadKbps: number; uploadKbps: number } | null;
    cpuSlowdown: number | null;
}

export const PROFILES: Record<ProfileName, Profile> = {
    normal: {description: 'No throttling: this machine\'s network and CPU', network: null, cpuSlowdown: null},
    // Lighthouse's default mobile throttling (a slow 4G connection on a mid-range phone).
    'lighthouse-mobile': {
        description: 'Lighthouse mobile throttling: +150 ms on every API and Clerk request (on top of this '
            + 'machine\'s own network, so slightly pessimistic), 1.6 Mbps down, 750 kbps up, CPU 4× slower',
        network: {addedLatencyMs: 150, downloadKbps: 1638.4, uploadKbps: 750},
        cpuSlowdown: 4,
    },
};

export interface Row {
    seq: number;
    at: string;
    action: ActionName;
    drum: string;
    status: 'ok' | 'timeout' | 'no-click';
    durationMs: number | null;
    apiMs: number | null;
    apiRequests: number;
}

export const CSV_HEADER = 'seq,at,action,class,drum,status,duration_ms,api_ms,api_requests\n';

export function toCsvRow(row: Row): string {
    const ms = (value: number | null) => (value === null ? '' : value.toFixed(1));
    return [
        row.seq, row.at, row.action, ACTIONS[row.action].cls, row.drum, row.status,
        ms(row.durationMs), ms(row.apiMs), row.apiRequests,
    ].join(',') + '\n';
}

/** Nearest-rank percentile of an ascending list: the smallest value with at least p of the list at or below it. */
export function nearestRank(sorted: number[], p: number): number {
    if (sorted.length === 0) throw new Error('nearestRank of an empty list');
    return sorted[Math.max(0, Math.ceil(p * sorted.length) - 1)];
}

/**
 * 1-based rank of the timing that is a 95% upper confidence bound on the true
 * p95, with no assumption about the distribution: the r-th fastest of n timings
 * is at or above the true p95 when fewer than r of them fall below it, which
 * has probability P(Bin(n, 0.95) ≤ r − 1). Returns the smallest r where that is
 * at least 95%, or null below n = 59, where even the max is not enough. At
 * n = 59 it is the max (test-plan §6); with more timings it sits below the max.
 */
export function p95BoundRank(n: number, quantile = 0.95, confidence = 0.95): number | null {
    // Upper tail P(X ≥ k) for X ~ Bin(n, quantile), summed from k = n down, in log space.
    let logPmf = n * Math.log(quantile); // log P(X = n)
    let tail = 0;
    let rank: number | null = null;
    for (let k = n; k >= 1; k--) {
        tail += Math.exp(logPmf);
        if (tail > 1 - confidence) break;
        rank = k;
        logPmf += Math.log(k) - Math.log(n - k + 1) + Math.log((1 - quantile) / quantile); // log P(X = k − 1)
    }
    return rank;
}

export interface ActionSummary {
    action: ActionName;
    cls: ActionClass;
    n: number;
    /** Timings that never responded; counted as over the limit. */
    failed: number;
    median: number | null;
    p95: number | null;
    /** 95% upper confidence bound on the true p95 (p95BoundRank); null below 59 timings. */
    bound: number | null;
    max: number | null;
    medianApi: number | null;
    p95Within: boolean | null;
    boundWithin: boolean | null;
}

export function summarise(rows: Row[]): ActionSummary[] {
    return (Object.keys(ACTIONS) as ActionName[]).map((action) => {
        const cls = ACTIONS[action].cls;
        const mine = rows.filter((row) => row.action === action);
        // A timing that never responded is slower than any limit, so it stays in the sample.
        const durations = mine
            .map((row) => (row.status === 'ok' && row.durationMs !== null ? row.durationMs : Infinity))
            .sort((a, b) => a - b);
        const api = mine.flatMap((row) => (row.apiMs === null ? [] : [row.apiMs])).sort((a, b) => a - b);
        const any = durations.length > 0;
        const p95 = any ? nearestRank(durations, 0.95) : null;
        const rank = p95BoundRank(durations.length);
        const bound = rank === null ? null : durations[rank - 1];
        const max = any ? durations[durations.length - 1] : null;
        return {
            action,
            cls,
            n: mine.length,
            failed: mine.filter((row) => row.status !== 'ok').length,
            median: any ? nearestRank(durations, 0.5) : null,
            p95,
            bound,
            max,
            medianApi: api.length ? nearestRank(api, 0.5) : null,
            p95Within: p95 === null ? null : withinLimit(cls, p95),
            boundWithin: bound === null ? null : withinLimit(cls, bound),
        };
    });
}

export interface RunMeta {
    runId: string;
    date: string;
    site: string;
    bundle: string;
    browser: string;
    viewport: string;
    profile: ProfileName;
    seed: number;
    target: number;
    stopped: string;
}

export function summaryMarkdown(meta: RunMeta, rows: Row[]): string {
    const ms = (value: number | null) =>
        value === null ? '–' : value === Infinity ? 'no response' : value.toFixed(0);
    const verdict = (value: boolean | null) => (value === null ? '–' : value ? 'yes' : '**no**');
    const lines = [
        `# QR-016 timing run ${meta.runId}`,
        '',
        '| Setting | Value |',
        '|---|---|',
        `| Date | ${meta.date} |`,
        `| Site | ${meta.site} (app bundle \`${meta.bundle}\`) |`,
        `| Browser | ${meta.browser}, ${meta.viewport} |`,
        `| Profile | \`${meta.profile}\`: ${PROFILES[meta.profile].description} |`,
        `| Operational profile | ${Math.round(P_LAUNCH * 100)}% launch; otherwise a new day (reset, retrieve, sign DI, sign on, sign cable check) |`,
        `| Seed | ${meta.seed} (rerun with \`QR016_SEED=${meta.seed}\`) |`,
        `| Target | at least ${meta.target} timings each for ${REQUIRED_ACTIONS.join(', ')} |`,
        `| Run | ${meta.stopped} |`,
        '',
        '| Action | Class | Limit (p95) | n | No response | Median (ms) | p95 (ms) | 95% bound on p95 (ms) | Max (ms) | Median API (ms) | p95 within limit | Bound within limit |',
        '|---|---|---|---|---|---|---|---|---|---|---|---|',
        ...summarise(rows).filter((s) => s.n > 0).map((s) =>
            `| ${ACTIONS[s.action].button} | ${s.cls} | ${LIMITS[s.cls].text} | ${s.n} | ${s.failed} | ${ms(s.median)} | ${ms(s.p95)} | ${ms(s.bound)} | ${ms(s.max)} | ${ms(s.medianApi)} | ${verdict(s.p95Within)} | ${verdict(s.boundWithin)} |`),
        '',
        'Each timing runs from the click event\'s timestamp to the first animation frame in which the',
        'expected response is in the DOM, both on the page\'s clock (`perf/timing.ts`). The paint after',
        'that frame is not included. "Median API" is the time spent in `/api/` requests during the action.',
        'p95 is nearest-rank. "95% bound on p95" is the timing that lies at or above the true p95 with',
        '95% confidence (a binomial order statistic, with no assumption about the distribution). It needs',
        'n ≥ 59: at 59 it is the max (test-plan §6), and with more timings it sits below the max. So',
        '"Bound within limit" is the stronger result. Raw timings: `timings.csv`.',
        '',
    ];
    return lines.join('\n');
}

/** Small seeded PRNG (mulberry32), so a run's sequence of actions can be repeated. */
export function mulberry32(seed: number): () => number {
    let state = seed >>> 0;
    return () => {
        state = (state + 0x6d2b79f5) >>> 0;
        let t = state;
        t = Math.imul(t ^ (t >>> 15), t | 1);
        t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}
