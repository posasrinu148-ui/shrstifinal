import { useCallback, useEffect, useState } from 'react';
import { LoginModal } from './components/LoginModal';
import { api } from './lib/api';
import {
  CapabilitiesResponse,
  DocumentDetail,
  DocumentSummary,
  SessionInfo,
} from './lib/types';
import { EditorPage } from './pages/EditorPage';
import { HomePage } from './pages/HomePage';
import { LandingPage } from './pages/LandingPage';
import { LoadingPage } from './pages/LoadingPage';
import { LoginPage } from './pages/LoginPage';
import { SignupPage } from './pages/SignupPage';

type Screen = 'landing' | 'login' | 'signup' | 'home' | 'loading' | 'editor';

interface Toast {
  message: string;
  tone: 'info' | 'error';
}

export default function App() {
  const [screen, setScreen] = useState<Screen>('landing');
  const [darkMode, setDarkMode] = useState(false);
  const [loginModalOpen, setLoginModalOpen] = useState(false);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [capabilities, setCapabilities] = useState<CapabilitiesResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [activeDoc, setActiveDoc] = useState<DocumentDetail | null>(null);
  const [loadingDoc, setLoadingDoc] = useState<{ id: string; filename: string } | null>(null);
  const [uploading, setUploading] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);

  const notify = useCallback((message: string, tone: 'info' | 'error' = 'info') => {
    setToast({ message, tone });
    window.setTimeout(() => {
      setToast((curr) => (curr?.message === message ? null : curr));
    }, 5000);
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
  }, [darkMode]);

  const refreshDocuments = useCallback(async () => {
    try {
      const list = await api.listDocuments();
      setDocuments(list);
    } catch {
      // session may not exist yet
    }
  }, []);

  useEffect(() => {
    api.getCapabilities().then(setCapabilities).catch(() => {});
    api
      .getSession()
      .then((s) => {
        setSession(s);
        if (s.authenticated) {
          setScreen('home');
          refreshDocuments();
        }
      })
      .catch(() => {});
  }, [refreshDocuments]);

  async function ensureGuestSession(displayName = 'Guest Reviewer'): Promise<SessionInfo | null> {
    try {
      const s = await api.startGuestSession(displayName);
      setSession(s);
      setLoginModalOpen(false);
      await refreshDocuments();
      return s;
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Unable to start guest session.', 'error');
      return null;
    }
  }

  async function handleContinueGuest(displayName = 'Guest Reviewer') {
    const s = await ensureGuestSession(displayName);
    if (s) setScreen('home');
  }

  async function handleLogout() {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    setSession(null);
    setDocuments([]);
    setActiveDoc(null);
    setScreen('landing');
  }

  function handleGoogleNotice() {
    notify(
      'External Google OAuth / Google Drive is not configured in this MVP. Documents remain private on the local server — use Upload PDF or Continue as Guest.',
      'info',
    );
  }

  async function handleUploadFile(file: File) {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      notify('Only PDF files are supported in the ClearDoc MVP.', 'error');
      return;
    }
    setUploading(true);
    try {
      if (!session?.authenticated) {
        const s = await ensureGuestSession();
        if (!s) return;
      }
      const doc = await api.uploadDocument(file);
      await refreshDocuments();
      if (doc.processing_status === 'ready' || doc.processing_status === 'partial') {
        setActiveDoc(doc);
        setScreen('editor');
      } else {
        setLoadingDoc({ id: doc.id, filename: doc.original_filename });
        setScreen('loading');
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Upload failed.', 'error');
    } finally {
      setUploading(false);
    }
  }

  async function handleOpenDocument(summary: DocumentSummary) {
    try {
      const doc = await api.getDocument(summary.id);
      if (doc.processing_status === 'processing' || doc.processing_status === 'uploaded') {
        setLoadingDoc({ id: doc.id, filename: doc.original_filename });
        setScreen('loading');
      } else {
        setActiveDoc(doc);
        setScreen('editor');
      }
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Could not open document.', 'error');
    }
  }

  async function handleDeleteDocument(docId: string) {
    try {
      await api.deleteDocument(docId);
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      if (activeDoc?.id === docId) setActiveDoc(null);
      notify('Document and private files deleted.');
    } catch (err) {
      notify(err instanceof Error ? err.message : 'Delete failed.', 'error');
    }
  }

  const handleGoHome = () => {
    refreshDocuments();
    setScreen(session?.authenticated ? 'home' : 'landing');
  };

  return (
    <>
      {screen === 'landing' && (
        <LandingPage
          session={session}
          darkMode={darkMode}
          capabilities={capabilities}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
          onOpenLoginModal={() => setLoginModalOpen(true)}
          onContinueGuest={() => handleContinueGuest()}
          onUploadFile={handleUploadFile}
          onGoogleDriveNotice={handleGoogleNotice}
        />
      )}

      {screen === 'login' && (
        <LoginPage
          darkMode={darkMode}
          authConfigured={Boolean(capabilities?.auth.configured)}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
          onBrandClick={() => setScreen('landing')}
          onContinueGuest={handleContinueGuest}
          onGoSignup={() => setScreen('signup')}
          onGoogleNotice={handleGoogleNotice}
        />
      )}

      {screen === 'signup' && (
        <SignupPage
          darkMode={darkMode}
          authConfigured={Boolean(capabilities?.auth.configured)}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
          onBrandClick={() => setScreen('landing')}
          onContinueGuest={handleContinueGuest}
          onGoLogin={() => setScreen('login')}
          onGoogleNotice={handleGoogleNotice}
        />
      )}

      {screen === 'home' && (
        <HomePage
          session={session}
          documents={documents}
          capabilities={capabilities}
          darkMode={darkMode}
          uploading={uploading}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
          onLogout={handleLogout}
          onUploadFile={handleUploadFile}
          onOpenDocument={handleOpenDocument}
          onDeleteDocument={handleDeleteDocument}
          onGoogleDriveNotice={handleGoogleNotice}
        />
      )}

      {screen === 'loading' && loadingDoc && (
        <LoadingPage
          session={session}
          documentId={loadingDoc.id}
          filename={loadingDoc.filename}
          darkMode={darkMode}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
          onGoHome={handleGoHome}
          onReady={(doc) => {
            setActiveDoc(doc);
            refreshDocuments();
            setScreen('editor');
          }}
          onFailed={(doc) => {
            refreshDocuments();
            notify(`Processing failed: ${doc.error_code ?? 'unknown error'}`, 'error');
          }}
        />
      )}

      {screen === 'editor' && activeDoc && (
        <EditorPage
          session={session}
          document={activeDoc}
          capabilities={capabilities}
          darkMode={darkMode}
          onToggleDarkMode={() => setDarkMode((d) => !d)}
          onGoHome={handleGoHome}
          onLogout={handleLogout}
          onDocumentUpdated={(doc) => {
            setActiveDoc(doc);
            refreshDocuments();
          }}
          onNotify={notify}
        />
      )}

      <LoginModal
        open={loginModalOpen}
        authConfigured={Boolean(capabilities?.auth.configured)}
        onClose={() => setLoginModalOpen(false)}
        onContinueGuest={() => handleContinueGuest()}
        onGoLogin={() => {
          setLoginModalOpen(false);
          setScreen('login');
        }}
        onGoSignup={() => {
          setLoginModalOpen(false);
          setScreen('signup');
        }}
        onGoogleNotice={handleGoogleNotice}
      />

      {toast && (
        <div
          role="status"
          className={[
            'fixed bottom-5 right-5 z-40 max-w-md px-gutter-md py-gutter-sm rounded-md border shadow-lg font-body text-body-sm flex items-center gap-gutter-sm',
            toast.tone === 'error'
              ? 'bg-light-error-container text-light-on-error-container border-light-error'
              : 'bg-light-inverse-surface text-light-inverse-on-surface border-light-outline',
          ].join(' ')}
        >
          <span>{toast.message}</span>
          <button
            type="button"
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
            className="opacity-80 hover:opacity-100"
          >
            <span className="material-symbols-outlined text-[16px]" aria-hidden="true">close</span>
          </button>
        </div>
      )}
    </>
  );
}
