import React from "react";

interface Props {
  /** Where this page sits, from the outside in; the page itself is the title. */
  trail?: React.ReactNode[];
  title: string;
  description?: string;
  actions?: React.ReactNode;
}

/** One h1 per page; title, context line and primary actions always in the same place (FR-005). */
export const PageHeader: React.FC<Props> = ({ trail, title, description, actions }) => (
  <header className="mmi-page-header">
    <div className="mmi-page-header__text">
      {trail && trail.length > 0 && (
        <p className="mmi-page-header__trail">
          {trail.map((step, i) => (
            <React.Fragment key={i}>
              {step} <span aria-hidden="true">/ </span>
            </React.Fragment>
          ))}
        </p>
      )}
      <h1 className="mmi-page-header__title" tabIndex={-1}>{title}</h1>
      {description && <p className="mmi-page-header__description">{description}</p>}
    </div>
    {actions && <div className="mmi-page-header__actions">{actions}</div>}
  </header>
);
