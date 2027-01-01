import type { ReactNode } from "react";
import logo from "../art/logo.svg";
import { follow, opens, stagePath } from "../route";
import type { Detail, Stage } from "../types";
import { Icon } from "./Icon";

const STEPS: [Stage, string][] = [["analysis", "Upload"], ["scenes", "Scenes"], ["creative", "Creative"], ["export", "Export"]];

/** The frame around every step: which one this is, what is behind and what comes next. `back` and `next` are the footer's, a phone's
 *  bottom bar, with the `status` between them; a step without both has none. */
export function Wizard({ stage, detail, notice, back, status, next, children }: {
  stage: Stage; detail?: Detail; notice?: ReactNode; back?: ReactNode; status?: ReactNode; next?: ReactNode; children: ReactNode;
}) {
  const here = STEPS.findIndex(([s]) => s === stage), steps = detail?.single ? STEPS.filter(([s]) => s === "scenes" || s === "export") : STEPS;
  return (
    <div className="wizard" data-stage={stage}>
      <header>
        <a className="brand" href="/" onClick={follow}><img src={logo} alt="This must be the reel" /></a>
        <nav aria-label="Steps">
          <ol>
            {steps.map(([s, name], i) => {
              const at = STEPS.findIndex(([x]) => x === s), can = !!detail && opens(detail, s), done = at < here || (can && detail.stages[s].state === "done");
              const mark = detail?.stages[s].state === "running" ? <span className="spin" /> : done && s !== stage ? <Icon name="tick" /> : i + 1;
              return (
                <li key={s} className={s === stage ? "here" : can ? "open" : ""}>
                  {can && s !== stage ? <a href={stagePath(detail.slug, s)} onClick={follow}><b>{mark}</b>{name}</a>
                    : <span aria-current={s === stage ? "step" : undefined}><b>{mark}</b>{name}</span>}
                </li>
              );
            })}
          </ol>
        </nav>
        {detail && !detail.single ? <a className="mine" href="/" onClick={follow} title={detail.name}>Your videos</a> : <span className="mine" />}
      </header>
      {notice && <div className="notices" role="alert">{notice}</div>}
      <main>{children}</main>
      {(back || next) && <footer>{back ?? <span />}<p role="status">{status}</p>{next}</footer>}
    </div>
  );
}

/** Something that went wrong, with what to do about it. */
export const Notice = ({ text, onClose, children }: { text: string; onClose?: () => void; children?: ReactNode }) => (
  <p className="notice"><span>{text}</span>{children}{onClose && <button type="button" className="round" aria-label="Close" onClick={onClose}><Icon name="close" /></button>}</p>
);

/** A page's one large title, in two tones: the last line in the blue of the sky. */
export const Title = ({ children, last }: { children: string; last?: string }) => <h1 className="title">{children}{last && <> <em>{last}</em></>}</h1>;

/** How far something is that takes a while: `share` 0 to 1. */
export const Progress = ({ share, label }: { share: number; label: string }) => (
  <div className="progress" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(share * 100)}><i style={{ width: `${Math.max(3, share * 100)}%` }} /></div>
);
