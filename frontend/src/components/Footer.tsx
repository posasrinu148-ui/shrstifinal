import React from 'react';

export const Footer: React.FC = () => {
  return (
    <footer className="w-full border-t border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-lowest">
      <div className="max-w-7xl mx-auto px-page-margin py-gutter-lg flex flex-wrap items-center justify-between gap-gutter-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
        <div className="flex flex-wrap items-center gap-gutter-lg">
          <span className="font-body text-body-sm">
            Telugu · Bengali · Hindi · Assamese
          </span>
          <span className="font-body text-body-sm">
            Private local processing · No silent edits
          </span>
        </div>
        <div className="flex items-center gap-gutter-md">
          <span className="font-body text-body-sm">
            ClearDoc — Government PDF Proofreading MVP
          </span>
        </div>
      </div>
    </footer>
  );
};
