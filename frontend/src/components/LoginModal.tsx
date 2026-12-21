import React from 'react';

interface LoginModalProps {
  open: boolean;
  authConfigured: boolean;
  onClose: () => void;
  onContinueGuest: () => void;
  onGoLogin: () => void;
  onGoSignup: () => void;
  onGoogleNotice: () => void;
}

export const LoginModal: React.FC<LoginModalProps> = ({
  open,
  authConfigured,
  onClose,
  onContinueGuest,
  onGoLogin,
  onGoSignup,
  onGoogleNotice,
}) => {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-30 flex items-center justify-center bg-light-scrim/30 p-gutter-md"
      role="dialog"
      aria-modal="true"
      aria-label="Login options"
    >
      <div className="w-full max-w-sm rounded-lg bg-light-secondary-container dark:bg-dark-secondary-container text-light-on-surface dark:text-dark-on-surface p-gutter-lg border border-light-outline-variant dark:border-dark-outline-variant shadow-md flex flex-col gap-gutter-lg">
        <div className="flex items-center justify-between gap-gutter-sm">
          <div className="flex items-center gap-gutter-sm">
            <img
              src="/assets/cleardoc-logo.png"
              alt="ClearDoc logo"
              className="w-8 h-8 rounded object-cover"
            />
            <span className="font-title text-title-md text-light-on-surface dark:text-dark-on-surface">
              Welcome to ClearDoc
            </span>
          </div>

          <button
            type="button"
            aria-label="Close"
            onClick={onClose}
            className="inline-flex items-center justify-center w-9 h-9 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-low transition-colors duration-state-change"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">
              close
            </span>
          </button>
        </div>

        {!authConfigured && (
          <p className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface bg-light-surface-container-lowest/80 dark:bg-dark-surface-container/80 rounded p-gutter-sm border border-light-outline-variant dark:border-dark-outline-variant">
            External authentication is not configured in this MVP. Continue as a guest for a private server-issued session.
          </p>
        )}

        <div className="flex flex-col gap-gutter-md pb-gutter-xs">
          <button
            type="button"
            onClick={onContinueGuest}
            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded bg-light-primary text-light-on-primary font-label text-label-lg hover:bg-light-secondary transition-colors duration-state-change"
          >
            <span className="material-symbols-outlined text-title-md" aria-hidden="true">
              person
            </span>
            <span>Continue as Guest</span>
          </button>

          <button
            type="button"
            onClick={onGoogleNotice}
            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low transition-colors duration-state-change"
          >
            <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
              <path
                d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                fill="#4285F4"
              />
              <path
                d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                fill="#34A853"
              />
              <path
                d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
                fill="#FBBC05"
              />
              <path
                d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
                fill="#EA4335"
              />
            </svg>
            <span>Continue with Google</span>
          </button>

          <button
            type="button"
            onClick={onGoLogin}
            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low transition-colors duration-state-change"
          >
            <span>Login</span>
          </button>

          <button
            type="button"
            onClick={onGoSignup}
            className="w-full inline-flex items-center justify-center gap-gutter-sm px-gutter-lg py-3 rounded bg-light-surface-container-lowest dark:bg-dark-surface-container text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-lg hover:bg-light-surface-container-low transition-colors duration-state-change"
          >
            <span>Sign up</span>
          </button>
        </div>
      </div>
    </div>
  );
};
