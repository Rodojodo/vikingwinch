import {render, screen, within} from '@testing-library/react';
import {describe, expect, it, vi} from 'vitest';
import {LoginPage} from './LoginPage';

vi.mock('@clerk/react', () => ({
    SignInButton: ({mode, children}: { mode?: string; children: React.ReactNode }) => (
        <div data-testid="clerk-sign-in" data-mode={mode}>{children}</div>
    ),
}));

describe('LoginPage', () => {
    it('offers a single Clerk modal sign-in', () => {
        render(<LoginPage/>);

        const signIn = screen.getByTestId('clerk-sign-in');
        expect(within(signIn).getByRole('button', {name: 'Sign In'})).toBeInTheDocument();
        expect(signIn).toHaveAttribute('data-mode', 'modal');
        expect(screen.getAllByRole('button')).toHaveLength(1);
    });

    it('does not offer public sign-up or a separate Microsoft button', () => {
        render(<LoginPage/>);

        expect(screen.queryByRole('button', {name: /sign up|create an account|microsoft/i})).not.toBeInTheDocument();
    });

    it('shows the invite-only welcome copy', () => {
        render(<LoginPage/>);

        expect(screen.getByText('Welcome back. Please sign in to continue to the winch operations dashboard.')).toBeInTheDocument();
    });
});
