import React, { useId } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons/paths";

interface Props {
  label: string;
  icon: IconName;
  /** Already formatted. Left out when there is no figure: the note says why. */
  value?: string | undefined;
  /** Only where a real limit exists: how much of it is used, from 0 to 1, told in words. */
  progress?: { ratio: number; text: string } | undefined;
  /** Beside the label, for example a help button. */
  help?: React.ReactNode;
  /** Notes, parts and definition. */
  children?: React.ReactNode;
  actions?: React.ReactNode;
}

/** A key figure (contracts/ui-patterns.md §2). Slots in a fixed order, so the cards of a row line up. */
export const FigureCard: React.FC<Props> = ({ label, icon, value, progress, help, children, actions }) => {
  const titleId = useId();
  return (
    <article className="mmi-figure" aria-labelledby={titleId}>
      <div className="mmi-figure__head">
        <h3 id={titleId} className="mmi-figure__label">
          {label}
        </h3>
        {help}
        <span className="mmi-figure__icon">
          <Icon name={icon} />
        </span>
      </div>
      {value !== undefined && <p className="mmi-figure__value">{value}</p>}
      {progress && (
        <>
          <progress className="mmi-progress" max={1} value={Math.min(1, Math.max(0, progress.ratio))} aria-label={label} aria-valuetext={progress.text} />
          <p className="mmi-figure__note">{progress.text}</p>
        </>
      )}
      {children}
      {actions && <div className="mmi-figure__actions">{actions}</div>}
    </article>
  );
};
