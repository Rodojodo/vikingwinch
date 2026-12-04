// @vitest-environment node
// FR-035 against the real template (test-plan §4). exportLog.test.ts mocks
// exceljs with a cell store that creates any address on demand, so a wrong
// cell address would still pass there. Here the real winch_log.xltx is loaded,
// the saved workbook is read back with real ExcelJS, and the labels next to
// H12/J12 confirm they are the template's cable-check cells.
import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import ExcelJS from 'exceljs';
import {beforeEach, describe, expect, it, vi} from 'vitest';
import * as fileSaver from 'file-saver';
import {exportLog} from './exportLog.ts';
import {getDayLog} from '../../features/day-ops/api/dayOpsClient.ts';
import {getBroughtForward, getWinch} from '../../features/winch-ops/api/winchClient.ts';
import {getOperatorsForSquadron} from '../../core/http/operatorsClient.ts';

vi.mock('../../features/day-ops/api/dayOpsClient.ts', () => ({getDayLog: vi.fn()}));
vi.mock('../../features/winch-ops/api/winchClient.ts', () => ({getWinch: vi.fn(), getBroughtForward: vi.fn()}));
vi.mock('../../core/http/operatorsClient.ts', () => ({getOperatorsForSquadron: vi.fn()}));
vi.mock('file-saver', () => ({saveAs: vi.fn()}));

const templatePath = fileURLToPath(new URL('../../assets/winch_log.xltx', import.meta.url));

describe('exportLog with the real winch_log.xltx template', () => {
    beforeEach(async () => {
        vi.clearAllMocks();
        const template = await readFile(templatePath);
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(template)));
        vi.mocked(getWinch).mockResolvedValue({id: 1, registration: 'REG123', squadron_id: 'sqn1'});
        vi.mocked(getBroughtForward).mockResolvedValue({left: 15, right: 25, hours: 100});
        vi.mocked(getOperatorsForSquadron).mockResolvedValue([
            {service_no: 'OP1', name: 'Operator One', squadron_id: 'sqn1'},
            {service_no: 'OP2', name: 'Operator Two', squadron_id: 'sqn1'},
            {service_no: 'OP3', name: 'Operator Three', squadron_id: 'sqn1'},
        ]);
    });

    it('FR-035: writes the cable-check operator into the cable-check cells of the template', async () => {
        // FR-035 acceptance fixture: finish day and cable check by different operators.
        vi.mocked(getDayLog).mockResolvedValue([
            {id: 1, winch_id: 1, squadron_id: 'sqn1', hours: 100, type: 'di', operator_sn: 'OP1', trainee: null, timestamp: '2026-09-09T08:00:00Z'},
            {id: 2, winch_id: 1, squadron_id: 'sqn1', hours: null, type: 'cable_check', operator_sn: 'OP2', trainee: null, timestamp: '2026-09-09T08:10:00Z'},
            {id: 3, winch_id: 1, squadron_id: 'sqn1', hours: 105, type: 'finish_day', operator_sn: 'OP3', trainee: null, timestamp: '2026-09-09T17:00:00Z'},
        ]);

        await exportLog({
            squadron: 'sqn1',
            winchId: 1,
            operatorSn: 'OP1',
            traineeSn: null,
            dayFinished: true,
            activeLauncherSn: 'OP1',
            leftHistory: [],
            rightHistory: [],
        });

        expect(fileSaver.saveAs).toHaveBeenCalledTimes(1);
        const saved = vi.mocked(fileSaver.saveAs).mock.calls[0][0] as Blob;
        const workbook = new ExcelJS.Workbook();
        await workbook.xlsx.load(await saved.arrayBuffer());
        const sheet = workbook.worksheets[0];

        // The template's own labels place the cable-check print and sign cells.
        expect(sheet.getCell('G12').value).toBe('Cable Check:');
        expect(sheet.getCell('I12').value).toBe('Sign:');
        expect(sheet.getCell('H12').value).toBe('Operator Two');
        expect(sheet.getCell('J12').value).toBe('Operator Two');
        // The DI cells on the same row keep the DI operator, so nothing is mixed up.
        expect(sheet.getCell('D12').value).toBe('Operator One');
    });
});
