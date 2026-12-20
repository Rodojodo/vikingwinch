import {Alert, Box, Button, Stack, Typography} from '@mui/material';
import {useEffect, useRef, useState} from 'react';


import {WinchDetailsSticker} from './WinchDetailsSticker.tsx';
import {useLaunchOps} from '../hooks/useLaunchOps.ts';
import {useSessionIdentity} from '../../../app/hooks/useSessionIdentity.ts';
import {ApiError} from '../../../core/http/fetchClient.ts';
import './LaunchPanel.css';
import {DrumControl} from "./DrumControl.tsx";
import {
    cardSurfaceSx,
    drumControlsRowSx,
    glassPanelSx,
    glowingPrimaryButtonSx,
    singleLineCenterTitleSx,
} from "../../../themes/styles.ts";
import type {SxProps, Theme} from "@mui/material/styles";

const ANIMATIONS = [
    'animFadeScale 0.6s cubic-bezier(0.2, 0, 0, 1) forwards', // M3 Emphasized
    'animSlideUp 0.6s cubic-bezier(0.2, 0, 0, 1) forwards',
    'animPop 0.5s cubic-bezier(0.34, 1.56, 0.64, 1) forwards',
    'animFlip 0.6s cubic-bezier(0.4, 0, 0.2, 1) forwards',
    'animWobble 0.6s ease-out forwards',
    'animSpinIn 0.6s ease-out forwards',
    'animElastic 0.8s ease forwards',
    'animTada 0.8s ease forwards',
    'animJello 0.8s ease forwards',
    'animDropBounce 0.7s ease-out forwards',
    'animRollIn 0.6s ease-out forwards',
    'animHeartbeat 0.7s ease forwards'
];

const POST_LAUNCH_COOLDOWN_THRESHOLD_MS = 2.5 * 60 * 1000; // 2.5 minutes

interface LaunchPanelProps {
    children?: React.ReactNode;
    cableCheckCompleted?: boolean;
    onSignCableCheck?: () => Promise<void>;
}

export const LaunchPanel = ({
    children,
    cableCheckCompleted = true,
    onSignCableCheck = async () => undefined,
}: LaunchPanelProps) => {
    const {derived, pendingDrums, executeLaunch, undoLaunch} = useLaunchOps();
    const {squadronId, winchId} = useSessionIdentity();
    const [launchNotice, setLaunchNotice] = useState<string | null>(null);
    
    const { leftTotal, rightTotal, leftLaunches, rightLaunches, leftLast, rightLast } = derived;

    const [isRecentLaunch, setIsRecentLaunch] = useState(false);

    useEffect(() => {
        const checkRecent = () => {
            let latestTime = 0;
            if (leftLast) latestTime = Math.max(latestTime, new Date(leftLast).getTime());
            if (rightLast) latestTime = Math.max(latestTime, new Date(rightLast).getTime());
            
            if (latestTime > 0) {
                const diff = Date.now() - latestTime;
                setIsRecentLaunch(diff < POST_LAUNCH_COOLDOWN_THRESHOLD_MS);
            } else {
                setIsRecentLaunch(false);
            }
        };

        checkRecent();
        const interval = setInterval(checkRecent, 1000);
        return () => clearInterval(interval);
    }, [leftLast, rightLast]);

    const [isResetting, setIsResetting] = useState(false);
    const [currentAnim, setCurrentAnim] = useState('none');
    const [isSigningCableCheck, setIsSigningCableCheck] = useState(false);
    const [cableCheckError, setCableCheckError] = useState<string | null>(null);
    
    const prevLaunchesRef = useRef({ left: leftTotal, right: rightTotal });
    const timersRef = useRef<ReturnType<typeof setTimeout>[]>([]);

    useEffect(() => {
        const prev = prevLaunchesRef.current;
        const leftChanged = leftTotal !== prev.left;
        const rightChanged = rightTotal !== prev.right;

        if (leftChanged || rightChanged) {
            // If they just became equal via a new launch (increase), trigger reset animation
            if (leftTotal === rightTotal && (leftTotal > prev.left || rightTotal > prev.right)) {
                setIsResetting(true);
                
                const timer1 = setTimeout(() => {
                    const randomAnim = ANIMATIONS[Math.floor(Math.random() * ANIMATIONS.length)];
                    setCurrentAnim(randomAnim);
                    setIsResetting(false);
                    
                    const timer2 = setTimeout(() => {
                        setCurrentAnim('none');
                    }, 700);
                    timersRef.current.push(timer2);
                }, 400); 
                timersRef.current.push(timer1);
            }
        }
        
        prevLaunchesRef.current = { left: leftTotal, right: rightTotal };
    }, [leftTotal, rightTotal]);

    useEffect(() => {
        const timers = timersRef.current;
        return () => {
            timers.forEach(clearTimeout);
        };
    }, []);

    const isActuallyEqual = leftTotal === rightTotal;
    const leftUsed = (leftTotal > rightTotal) || (isActuallyEqual && isResetting);
    const rightUsed = (rightTotal > leftTotal) || (isActuallyEqual && isResetting);

    // A 409 means the server refused the launch because that drum is already
    // ahead (e.g. a repeat tap, or another device recorded a launch).
    const handleLaunchError = (err: unknown) => {
        if (err instanceof ApiError && err.status === 409) {
            setLaunchNotice(err.message);
            return;
        }
        console.error(err);
    };

    const handleLaunchLeft = () => executeLaunch('left').catch(handleLaunchError);
    const handleLaunchRight = () => executeLaunch('right').catch(handleLaunchError);
    
    const handleUndoLeft = () => undoLaunch('left').catch(console.error);
    const handleUndoRight = () => undoLaunch('right').catch(console.error);

    const handleBurnLeft = () => executeLaunch('left', true).catch(handleLaunchError);
    const handleBurnRight = () => executeLaunch('right', true).catch(handleLaunchError);

    const handleSignCableCheck = async () => {
        setIsSigningCableCheck(true);
        setCableCheckError(null);
        try {
            await onSignCableCheck();
        } catch (err) {
            setCableCheckError(err instanceof Error ? err.message : 'Failed to sign cable check');
        } finally {
            setIsSigningCableCheck(false);
        }
    };

    return (
        <Box sx={[glassPanelSx, {maxWidth: 540, gap: 3}] as SxProps<Theme>}>
            <Box sx={{ textAlign: 'center', width: '100%' }}>
                <Typography variant="h2" sx={{...singleLineCenterTitleSx, mb: 1}}>
                    Launch Panel
                </Typography>
                
                <WinchDetailsSticker 
                    isRecentLaunch={isRecentLaunch} 
                    squadron={squadronId}
                    winchId={winchId}
                />
            </Box>

            {launchNotice && (
                <Alert severity="warning" onClose={() => setLaunchNotice(null)} sx={{ width: '100%' }}>
                    {launchNotice}
                </Alert>
            )}
            
            {!cableCheckCompleted ? (
                <Stack spacing={2} sx={{width: '100%'}}>
                    <Box
                        sx={[cardSurfaceSx, {p: 2, textAlign: 'center'}] as SxProps<Theme>}
                    >
                        <Typography variant="subtitle1">
                            A cable check must be signed before launches can be recorded.
                        </Typography>
                    </Box>
                    {cableCheckError && <Alert severity="error">{cableCheckError}</Alert>}
                    <Button
                        fullWidth
                        onClick={handleSignCableCheck}
                        disabled={isSigningCableCheck}
                        sx={glowingPrimaryButtonSx}
                    >
                        {isSigningCableCheck ? 'Signing...' : 'Sign Cable Check'}
                    </Button>
                </Stack>
            ) : (
                <Stack direction="row" sx={drumControlsRowSx}>
                    <DrumControl
                        drumType="left"
                        launches={leftLaunches}
                        lastLaunch={leftLast}
                        isLoading={pendingDrums.left}
                        isUsed={leftUsed}
                        isResetting={isResetting}
                        currentAnim={currentAnim}
                        onLaunch={handleLaunchLeft}
                        onBurn={handleBurnLeft}
                        onUndo={handleUndoLeft}
                    />
                    <DrumControl
                        drumType="right"
                        launches={rightLaunches}
                        lastLaunch={rightLast}
                        isLoading={pendingDrums.right}
                        isUsed={rightUsed}
                        isResetting={isResetting}
                        currentAnim={currentAnim}
                        onLaunch={handleLaunchRight}
                        onBurn={handleBurnRight}
                        onUndo={handleUndoRight}
                    />
                </Stack>
            )}

            <Box sx={{ width: '100%', display: 'flex', flexDirection: 'column', gap: 2 }}>
                {children}
            </Box>
        </Box>
    );
};

export default LaunchPanel;
