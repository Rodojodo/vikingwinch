import {useEffect, useState} from 'react';
import {Show, useAuth, UserButton, useUser} from '@clerk/react';
import {Box, Typography} from '@mui/material';
import type {SxProps, Theme} from '@mui/material/styles';
import '../App.css';
import {WinchOpsPage} from './WinchOpsPage';
import {LoginPage} from './LoginPage';
import {appBackgroundSx} from '../themes/styles';
import {setApiTokenProvider} from '../core/http/fetchClient';
import {getCurrentOperator} from '../core/http/operatorsClient';

const CLERK_JWT_TEMPLATE = import.meta.env.VITE_CLERK_JWT_TEMPLATE || 'vikingwinch_api';

/**
 * Root component. Clerk is the sole identity provider; Microsoft accounts sign in through Clerk's Microsoft connection.
 */
function App() {
    const {user, isLoaded, isSignedIn} = useUser();
    const {getToken} = useAuth();
    const [currentOperator, setCurrentOperator] = useState<Awaited<ReturnType<typeof getCurrentOperator>> | null>(null);
    const [operatorError, setOperatorError] = useState<string | null>(null);

    const isUserSignedIn = isSignedIn ?? Boolean(user);
    const userId = user?.id ?? null;

    useEffect(() => {
        setApiTokenProvider(async () => getToken({template: CLERK_JWT_TEMPLATE}));
        return () => setApiTokenProvider(null);
    }, [getToken]);

    useEffect(() => {
        if (!isLoaded || !isUserSignedIn || !userId) {
            // oxlint-disable-next-line react/set-state-in-effect
            setCurrentOperator(null);
            // oxlint-disable-next-line react/set-state-in-effect
            setOperatorError(null);
            return;
        }

        let isMounted = true;
        // oxlint-disable-next-line react/set-state-in-effect
        setCurrentOperator(null);
        // oxlint-disable-next-line react/set-state-in-effect
        setOperatorError(null);
        getCurrentOperator()
            .then((operator) => {
                if (isMounted) setCurrentOperator(operator);
            })
            .catch((error: unknown) => {
                if (isMounted) {
                    console.error('Failed to load authenticated operator:', error);
                    setOperatorError('Your account is not mapped to an operator. Contact an administrator.');
                }
            });
        return () => {
            isMounted = false;
        };
    }, [isLoaded, isUserSignedIn, userId]);

    if (!isLoaded) {
        return (
            <div style={{
                color: 'white',
                display: 'flex',
                justifyContent: 'center',
                alignItems: 'center',
                height: '100vh'
            }}>
                Loading profile...
            </div>
        );
    }

    return (
        <>
            <Show when="signed-in">
                {currentOperator ? (
                    <WinchOpsPage
                        squadronId={currentOperator.squadron_id}
                        operatorSn={currentOperator.service_no}
                    />
                ) : operatorError ? (
                    <Box sx={[appBackgroundSx, { minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', p: 3 }] as SxProps<Theme>}>
                        <Typography color="error">{operatorError}</Typography>
                    </Box>
                ) : (
                    <Box sx={[appBackgroundSx, { minHeight: '100vh', position: 'relative' }] as SxProps<Theme>}>
                        <Box sx={{ position: 'absolute', top: 16, right: 16 }}><UserButton/></Box>
                        <Typography sx={{ m: 'auto' }}>Loading operator profile...</Typography>
                    </Box>
                )}
            </Show>
            <Show when="signed-out">
                <LoginPage/>
            </Show>
        </>
    );
}

export default App;
