import { createContext, useContext } from "react";
import type { Detail } from "./types";

/** The open reel, for every stage's screen: `reload` after something changed how its stages stand. */
export type Reel = { slug: string; detail: Detail; reload: () => Promise<void> };
export const ReelContext = createContext<Reel | null>(null);
export const useReel = (): Reel => useContext(ReelContext)!;
