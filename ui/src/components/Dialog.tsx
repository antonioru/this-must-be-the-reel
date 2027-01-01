import { useEffect, useRef, type ReactNode } from "react";
import { Icon } from "./Icon";

/** The native dialog, open while it is on the page: it traps the focus, Esc or a tap beside it calls `onClose`, and the focus goes back
 *  where it was. On a phone it is a sheet that comes up from the bottom. `beside`: it leaves the preview in sight, and a tap on that
 *  does not close it. The element with `data-first` has the first focus. */
export function Dialog({ title, picture, beside, children, onClose }: { title: string; picture?: string; beside?: boolean; children: ReactNode; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!, before = document.activeElement as HTMLElement | null;
    if (beside && matchMedia("(max-width: 719px)").matches) document.querySelector(".viewer")?.scrollIntoView({ block: "start" }); // a phone: the video goes to the top, the sheet lies under it
    el.showModal();
    el.querySelector<HTMLElement>("[data-first]")?.focus(); // not autoFocus: React focuses that before the dialog is open
    if (!beside) setTimeout(() => el.setAttribute("closedby", "any")); // not at once: a tap on a choice in a list opens it, and would count as one beside it
    return () => { el.close(); before?.focus?.(); };
  }, []);
  return (
    <dialog ref={ref} className={beside ? "beside" : ""} aria-label={title} onCancel={e => { e.preventDefault(); onClose(); }}>
      <div className="dialog-head">
        {picture && <img src={picture} alt="" />}
        <h2>{title}</h2>
        <button type="button" className="round" aria-label="Close" onClick={onClose}><Icon name="close" /></button>
      </div>
      {children}
    </dialog>
  );
}
