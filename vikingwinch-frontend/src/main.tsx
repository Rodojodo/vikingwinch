import {ClerkProvider} from '@clerk/react';
import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {ThemeProvider} from '@mui/material/styles';
import CssBaseline from '@mui/material/CssBaseline';
import './index.css';
import {appTheme} from './themes/theme'; // Import your new theme
import App from './pages/App.tsx';

// Support official Clerk integration variables (NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY) alongside VITE_ prefix
const PUBLISHABLE_KEY =
    import.meta.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY ||
    import.meta.env.VITE_CLERK_PUBLISHABLE_KEY ||
    import.meta.env.CLERK_PUBLISHABLE_KEY;

const renderApp = () => {
    if (!PUBLISHABLE_KEY) {
        createRoot(document.getElementById('root')!).render(
            <div style={{
                color: 'white',
                padding: '2rem',
                textAlign: 'center',
                fontFamily: 'sans-serif',
                height: '100vh',
                display: 'flex',
                flexDirection: 'column',
                justifyContent: 'center',
                alignItems: 'center'
            }}>
                <h2>Clerk Configuration Error</h2>
                <p>Missing Clerk Publishable Key (NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY or VITE_CLERK_PUBLISHABLE_KEY).</p>
            </div>
        );
        return;
    }

    createRoot(document.getElementById('root')!).render(
        <StrictMode>
            <ClerkProvider publishableKey={PUBLISHABLE_KEY} afterSignOutUrl="/">
                <ThemeProvider theme={appTheme}>
                    <CssBaseline/>
                    <App/>
                </ThemeProvider>
            </ClerkProvider>
        </StrictMode>
    );
};

renderApp();
