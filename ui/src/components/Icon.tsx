const LINES = {
  back: "M15 5l-7 7 7 7", next: "M9 5l7 7-7 7", close: "M6 6l12 12M18 6L6 18", tick: "M5 12.5l5 5L19.5 7", undo: "M9 6L4.5 10.5 9 15M5 10.5h9a5 5 0 010 10h-3",
  plus: "M12 5v14M5 12h14", folder: "M3.5 18.5v-13h6l2.5 3h8.5v10z", search: "M10.5 17a6.5 6.5 0 100-13 6.5 6.5 0 000 13zM15.5 15.5L20 20",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1", save: "M12 4v11M7.5 10.5L12 15l4.5-4.5M5 20h14",
};
const SHAPES = { play: "M7 4.5v15a1 1 0 001.5.9l12-7.5a1 1 0 000-1.8l-12-7.5A1 1 0 007 4.5z", pause: "M6 4h4.5v16H6zM13.5 4H18v16h-4.5z" };
export type IconName = keyof typeof LINES | keyof typeof SHAPES;

export const Icon = ({ name }: { name: IconName }) => (
  <svg className={name in SHAPES ? "icon" : "icon line"} viewBox="0 0 24 24" aria-hidden="true"><path d={{ ...LINES, ...SHAPES }[name]} /></svg>
);
