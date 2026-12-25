"use client";

import { Download, LoaderCircle } from "lucide-react";
import { useState, useTransition } from "react";

import { type Looked, type Report, sendSettings } from "@/app/teams/[team]/settings-file/actions";
import { Button, buttonLook } from "@/components/button";
import { CheckBox, TextArea } from "@/components/field";
import { Notice } from "@/components/notice";
import type { SettingsFile } from "@/control-plane/schema";

type Parts = { team: string; name: string; settings: SettingsFile };

/** First check, then apply. Only a text that was checked can be applied, so nobody is surprised by what happens. */
export function SettingsEditor({ team, name, settings }: Parts) {
  const [text, setText] = useState(() => JSON.stringify(settings, null, 2));
  const [removesOthers, setRemovesOthers] = useState(false);
  const [looked, setLooked] = useState<Looked | null>(null);
  const [isAsking, startAsking] = useTransition();

  const isOfThisText = looked?.text === text && looked.removesOthers === removesOthers;
  const report = isOfThisText && "report" in looked ? looked.report : null;
  const canApply = report !== null && report.troubles.length === 0 && report.changes.length > 0 && !report.isApplied;
  const send = (isApplied: boolean) =>
    startAsking(async () => setLooked(await sendSettings(team, text, removesOthers, isApplied)));

  return (
    <div className="grid gap-4">
      <TextArea
        label="Settings"
        rows={24}
        spellCheck={false}
        className="font-mono text-xs"
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <div className="flex flex-wrap items-center gap-3">
        <a
          href={`data:application/json;charset=utf-8,${encodeURIComponent(text)}`}
          download={`${name}-settings.json`}
          className={buttonLook("plain")}
        >
          <Download className="size-4" aria-hidden="true" />
          Download
        </a>
        <label className="flex max-w-full flex-wrap items-center gap-2">
          <span className="text-muted">or open a file</span>
          <input
            type="file"
            className="max-w-full min-w-0"
            accept="application/json,.json"
            onChange={async (event) => {
              const file = event.target.files?.[0];
              if (file) setText(await file.text());
            }}
          />
        </label>
      </div>
      <CheckBox
        label="Remove what is not in the file"
        hint="Only in the parts that the file has. An empty list then removes everything of its kind."
        checked={removesOthers}
        onChange={(event) => setRemovesOthers(event.target.checked)}
      />
      <div className="flex flex-wrap items-center justify-end gap-2">
        {isAsking && <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />}
        <Button disabled={isAsking} onClick={() => send(false)}>
          Check
        </Button>
        <Button look="main" disabled={isAsking || !canApply} onClick={() => send(true)}>
          Apply these changes
        </Button>
      </div>
      <div role="status" className="grid gap-3 empty:hidden">
        {isOfThisText && "problem" in looked && <Notice kind="bad">{looked.problem}</Notice>}
        {report && <Result {...report} />}
      </div>
    </div>
  );
}

function Result({ isApplied, changes, troubles, others }: Report) {
  const title = isApplied ? "Applied. This has changed" : "What would change";
  return (
    <>
      {troubles.length > 0 && (
        <Notice kind="bad">
          <p>This file cannot be applied, and nothing has changed.</p>
          <ul className="mt-1 list-disc pl-4" aria-label="Problems">
            {troubles.map((trouble) => (
              <li key={trouble}>{trouble}</li>
            ))}
          </ul>
        </Notice>
      )}
      {changes.length === 0 && troubles.length === 0 && <p>Everything is already as the file says.</p>}
      {changes.length > 0 && (
        <div>
          <h3 className="font-medium">{title}</h3>
          <ul className="mt-1 grid gap-1.5" aria-label={title}>
            {changes.map(({ what, name, details }, place) => (
              <li key={place}>
                {what} {name && <code>{name}</code>}
                {details.map((detail) => (
                  <div key={detail} className="text-muted pl-4 text-xs break-words">
                    {detail}
                  </div>
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}
      {others.length > 0 && (
        <p className="text-muted text-xs">Not in the file, and staying as they are: {others.join(", ")}.</p>
      )}
    </>
  );
}
