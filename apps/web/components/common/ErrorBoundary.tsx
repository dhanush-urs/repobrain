"use client";

import React, { Component, ErrorInfo, ReactNode } from "react";
import { AlertCircle } from "lucide-react";

interface Props {
  children: ReactNode;
  fallbackMessage?: string;
}

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends Component<Props, State> {
  public state: State = {
    hasError: false,
  };

  public static getDerivedStateFromError(_: Error): State {
    return { hasError: true };
  }

  public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
    console.error("Uncaught error in component:", error, errorInfo);
  }

  public render() {
    if (this.state.hasError) {
      return (
        <div className="surface-flat rounded-[4px] p-5 flex flex-col items-center justify-center text-center space-y-2 border border-destructive/20 bg-destructive/5">
          <AlertCircle className="h-5 w-5 text-destructive/70" />
          <p className="text-sm font-medium text-destructive">
            {this.props.fallbackMessage || "This component failed to render."}
          </p>
          <p className="text-xs text-muted/60">
            Our team has been notified.
          </p>
        </div>
      );
    }

    return this.props.children;
  }
}
