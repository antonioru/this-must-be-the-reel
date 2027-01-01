import { useState } from "react";
import claude from "../art/claude.svg";
import { Icon } from "./Icon";

/** The page has no field to write to Claude: what its buttons do not do, the user says in the conversation. `like`: an example or two. */
export const Hint = ({ like }: { like: string[] }) => (
  <p className="hint"><img src={claude} alt="" /><span>Want it different? Just tell Claude in the chat: {like.map(x => `“${x}”`).join(" or ")}. It sees what you have open here.</span></p>
);

/** Copies the .say beside it, without their looks. The pane beside the conversation refuses navigator.clipboard, so this is the old way. It leaves them
    marked: where it is refused too, the user's own keys copy them. */
export function Copy() {
  const [copied, setCopied] = useState(false);
  return <button type="button" className="small" onClick={e => {
    const words = e.currentTarget.parentElement!.querySelector<HTMLElement>(".say")!;
    words.oncopy = c => { c.clipboardData!.setData("text", words.innerText); c.preventDefault(); };
    getSelection()!.selectAllChildren(words);
    setCopied(document.execCommand("copy"));
  }}><Icon name={copied ? "tick" : "copy"} />{copied ? "Copied" : "Copy"}</button>;
}

/** Nobody in the conversation hears the page now: a sentence that the user writes there. */
export const Write = ({ why, say }: { why: string; say: string }) => (
  <div className="write"><img src={claude} alt="" /><p>{why} Write this to Claude in the chat: <b className="say">{say}</b></p><Copy /></div>
);
