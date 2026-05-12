"use client";

/**
 * GuidedDemoLayout — fallback layout shown when GuidedDemoClient cannot
 * render (e.g. no API data and component unavailable).
 *
 * This component intentionally contains NO hardcoded data. It renders
 * structural chrome only and prompts the user to trigger generation.
 */

import React from "react";
import { Presentation } from "lucide-react";
import { EmptyState } from "@/components/common/EmptyState";

type Props = {
  repoId: string;
  data: any;
};

export function GuidedDemoLayout({ repoId, data }: Props) {
  // If real data is available, this component should not be used —
  // GuidedDemoClient handles the full data-driven experience.
  // This layout is a structural fallback only.
  return (
    <div className="space-y-6 pb-16">
      <header className="secondary-focus">
        <div className="flex items-center gap-3">
          <Presentation size={20} className="text-muted shrink-0" />
          <div>
            <h1 className="text-title">Guided Demo</h1>
            <p className="text-body">
              Step-by-step architecture walkthrough and viva Q&amp;A.
            </p>
          </div>
        </div>
      </header>

      <EmptyState
        icon={<Presentation size={18} className="opacity-40" />}
        title="Demo not generated"
        description="Trigger a full analysis to generate the guided demo walkthrough, execution paths, and Q&A."
      />
    </div>
  );
}
