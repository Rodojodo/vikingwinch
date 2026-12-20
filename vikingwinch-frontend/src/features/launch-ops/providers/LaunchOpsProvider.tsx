import React, { useCallback, useMemo, useReducer, useRef, useState } from 'react';
import type { DrumPosition } from '../../../core/types';
import type { DerivedWinchState, LaunchPayload, LaunchRecord, LaunchResponse } from '../types';
import { initialLaunchState, launchReducer } from '../state/launchReducer';
import { postLaunchToDb, removeLaunchFromDb } from '../api/launchClient';
import { toLaunchRecord } from '../api/launchMapper';
import { useSessionIdentity } from '../../../app/hooks/useSessionIdentity';
import { LaunchOpsContext } from '../hooks/useLaunchOps';

export interface LaunchOpsProviderProps {
    children: React.ReactNode;
    activeLauncherSn?: string | null;
    traineeSn?: string | null;
}

export const LaunchOpsProvider: React.FC<LaunchOpsProviderProps> = ({
    children,
    activeLauncherSn = null,
    traineeSn: _traineeSn = null,
}) => {
    const [state, dispatch] = useReducer(launchReducer, initialLaunchState);
    const { winchId, operatorSn, squadronId } = useSessionIdentity();
    // The ref is the guard: it is set synchronously, so it catches taps that
    // land before React re-renders. The state mirrors it to disable the buttons.
    const inFlightRef = useRef<Record<DrumPosition, boolean>>({ left: false, right: false });
    const [pendingDrums, setPendingDrums] = useState<Record<DrumPosition, boolean>>({ left: false, right: false });

    const setInFlight = useCallback((drum: DrumPosition, value: boolean) => {
        inFlightRef.current = { ...inFlightRef.current, [drum]: value };
        setPendingDrums(inFlightRef.current);
    }, []);

    const derived = useMemo<DerivedWinchState>(() => {
        const leftTotal = state.leftHistory.length;
        const rightTotal = state.rightHistory.length;
        const leftLaunches = state.leftHistory.filter(r => !r.burn).length;
        const rightLaunches = state.rightHistory.filter(r => !r.burn).length;
        const leftLastRecord = state.leftHistory[leftTotal - 1];
        const rightLastRecord = state.rightHistory[rightTotal - 1];
        const leftLast = leftLastRecord?.timestamp ?? null;
        const rightLast = rightLastRecord?.timestamp ?? null;

        let lastDrum: DrumPosition | null = null;
        if (leftLastRecord || rightLastRecord) {
            if (!leftLastRecord) lastDrum = 'right';
            else if (!rightLastRecord) lastDrum = 'left';
            else {
                const leftTime = leftLast ? new Date(leftLast).getTime() : 0;
                const rightTime = rightLast ? new Date(rightLast).getTime() : 0;
                lastDrum = leftTime > rightTime ? 'left' : 'right';
            }
        }

        return {
            leftTotal,
            rightTotal,
            leftLaunches,
            rightLaunches,
            leftLast,
            rightLast,
            lastDrum,
            leftLastRecord,
            rightLastRecord,
        };
    }, [state]);

    const executeLaunch = useCallback(async (drum: DrumPosition, burn: boolean = false, traineeSnOverride?: string | null) => {
        if (!winchId) throw new Error('Winch not selected');
        if (!squadronId) throw new Error('Squadron not selected');
        const effectiveOperator = traineeSnOverride ?? activeLauncherSn ?? operatorSn;
        const payload: LaunchPayload = {
            squadron_id: squadronId,
            winch_id: winchId,
            operator_sn: effectiveOperator,
            drum,
            is_burn: burn,
        };
        if (inFlightRef.current[drum]) return;
        setInFlight(drum, true);
        try {
            const response = await postLaunchToDb(payload);
            const record = toLaunchRecord(response);
            dispatch({ type: 'RECORD_LAUNCH', payload: { drum, record } });
        } finally {
            setInFlight(drum, false);
        }
    }, [winchId, operatorSn, squadronId, activeLauncherSn, setInFlight]);

    const undoLaunch = useCallback(async (drum: DrumPosition) => {
        const record = drum === 'left' ? derived.leftLastRecord : derived.rightLastRecord;
        if (!record) throw new Error('No launches to undo');

        await removeLaunchFromDb(record.id);
        dispatch({ type: 'UNDO_LAUNCH', payload: { drum } });
    }, [derived]);

    const hydrateHistory = useCallback((launches: LaunchResponse[]) => {
        const left: LaunchRecord[] = [];
        const right: LaunchRecord[] = [];
        for (const item of launches) {
            const record = toLaunchRecord(item);
            if (item.drum === 'left') left.push(record);
            else right.push(record);
        }
        dispatch({ type: 'HYDRATE_HISTORY', payload: { left, right } });
    }, []);

    const addRemarkToState = useCallback((drum: DrumPosition, id: number, remark: string | null) => {
        dispatch({ type: 'ADD_REMARK', payload: { drum, id, remark } });
    }, []);

    return (
        <LaunchOpsContext.Provider
            value={{
                leftHistory: state.leftHistory,
                rightHistory: state.rightHistory,
                derived,
                pendingDrums,
                executeLaunch,
                undoLaunch,
                hydrateHistory,
                addRemarkToState,
            }}
        >
            {children}
        </LaunchOpsContext.Provider>
    );
};
