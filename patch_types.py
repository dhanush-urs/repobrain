import re
file_path = "apps/web/lib/types.ts"
with open(file_path, "r") as f:
    content = f.read()

old_interface = """export type OverviewInsights = {
  totalFiles: number;
  primaryFramework?: string | null;
  architectureMode?: string | null;
  analysisConfidence?: "HIGH" | "MEDIUM" | "LOW" | null;
  languages: Array<{ name: string; count: number; scaledCount?: number }>;
  stack: Record<string, Array<{ name: string; confidence: number; evidence: string[] }>>;
};"""

new_interface = """export type OverviewInsights = {
  totalFiles: number;
  primaryFramework?: string | null;
  architectureMode?: string | null;
  analysisConfidence?: "HIGH" | "MEDIUM" | "LOW" | null;
  languages: Array<{ name: string; count: number; scaledCount?: number }>;
  stack: Record<string, Array<{ name: string; confidence: number; evidence: string[] }>>;
  analysisState?: string;
  analysisComplete?: boolean;
  analysisCompletedAt?: string | null;
  repoMode?: string | null;
  intelligenceCompleteness?: string | null;
};"""

if old_interface in content:
    content = content.replace(old_interface, new_interface)
    with open(file_path, "w") as f:
        f.write(content)
    print("Done patching types")
else:
    print("Types interface not found, failed again.")
