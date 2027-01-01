import { Alert, Button } from "@mantine/core";
import { useCallback, useEffect, useState, type ComponentType } from "react";
import { api, ApiError } from "./api";
import { JobsContext, useJobs, useJobsNow } from "./jobs";
import { ReelContext } from "./reel";
import { firstStage, go, opens, stagePath, useRoute } from "./route";
import { Creative } from "./steps/creative/Creative";
import { Export } from "./steps/export/Export";
import { Scenes } from "./steps/scenes/Scenes";
import { Analysis, Upload } from "./steps/upload/Upload";
import type { Detail, Stage } from "./types";
import { Notice, Opening, Wizard } from "./components/Wizard";

const SCREENS: Record<Stage, ComponentType> = { analysis: Analysis, scenes: Scenes, creative: Creative, export: Export };

export function App() {
  const route = useRoute();
  return <JobsContext value={useJobs(route.at === "reel" ? route.slug : null)}>{route.at === "reel" ? <Open key={route.slug} slug={route.slug} stage={route.stage} /> : <Home />}</JobsContext>;
}

/** A new video; a server for one edit (`reel-ui --analysis A --edit E`) has only that one, so it goes straight there. */
function Home() {
  const [known, setKnown] = useState(false);
  useEffect(() => {
    api.projects().then(async ({ projects: [p, more] }) => p && !more && p.slug === "edit" && (await api.project(p.slug)).single)
      .catch(() => false) // the screen says what is wrong
      .then(single => (single ? go(stagePath("edit", "scenes"), { replace: true }) : setKnown(true)));
  }, []);
  return known ? <Upload /> : null;
}

/** One video: what every step needs of it, then the step. One that is not open yet leads to the one that is. */
function Open({ slug, stage }: { slug: string; stage: Stage | null }) {
  const [detail, setDetail] = useState<Detail | null>(null), [error, setError] = useState<string | null>(null), { running, error: offline } = useJobsNow();
  const reload = useCallback(async () => {
    try {
      setDetail(await api.project(slug));
      setError(null);
    } catch (e) {
      setError((e as ApiError).message);
    }
  }, [slug]);
  useEffect(() => { reload(); }, [reload, running?.started]); // a job's start and its end move the steps
  const at = detail && (stage && opens(detail, stage) ? stage : firstStage(detail));
  useEffect(() => { if (at && at !== stage) go(stagePath(slug, at), { replace: true }); }, [slug, stage, at]);
  if (!detail || !at) return (
    <Wizard stage={stage ?? "analysis"} notice={error && <Notice text={error}><Button variant="default" size="xs" onClick={reload}>Try again</Button></Notice>}>
      {!error && <Opening />}
    </Wizard>
  );
  const Screen = SCREENS[at];
  return (
    <ReelContext value={{ slug, detail, reload }}>
      <Screen key={at} />
      {offline && <Alert className="offline" variant="filled" color="gray.9">{offline}</Alert>}
    </ReelContext>
  );
}
