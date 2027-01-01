type Props = {
  message: string | null;
};

export function ActionConsole({ message }: Props) {
  if (!message) return null;

  return (
    <div className="surface-flat p-4 font-mono">
      <div className="mb-3 text-meta font-bold uppercase tracking-widest text-success">
        Action Console
      </div>
      <pre className="text-[11px] text-muted-foreground whitespace-pre-wrap">
        {message}
      </pre>
    </div>
  );
}
