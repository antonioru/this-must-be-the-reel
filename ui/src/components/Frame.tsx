import type { ReactNode } from "react";
import { at } from "../api";
import { noFrame } from "../steps/upload/start";

/** The preview's place while nothing plays yet: the same card, with a picture of the video in it, or the field to drop it on. `children` stand under it. */
export const Frame = ({ picture, children }: { picture: ReactNode; children?: ReactNode }) => (
  <section className="viewer still" aria-label="Your video"><div className="screen"><div className="phone">{picture}</div></div>{children}</section>
);
/** The video as it was filmed. */
export const Thumb = ({ slug }: { slug: string }) => <Frame picture={<img src={at(slug, "thumb.jpg")} alt="" onError={noFrame} />} />;
