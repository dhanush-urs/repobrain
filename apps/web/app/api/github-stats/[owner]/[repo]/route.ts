import { NextRequest, NextResponse } from "next/server";

const CACHE_DURATION = 60 * 60 * 1000; // 1 hour

// Simple in-memory cache
const cache = new Map<string, { data: any; timestamp: number }>();

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ owner: string; repo: string }> }
) {
  const { owner, repo } = await params;
  const cacheKey = `${owner}/${repo}`;

  // Check cache
  const cached = cache.get(cacheKey);
  if (cached && Date.now() - cached.timestamp < CACHE_DURATION) {
    return NextResponse.json(cached.data, {
      headers: {
        "Cache-Control": "public, max-age=3600, stale-while-revalidate=86400",
      },
    });
  }

  try {
    const githubToken = process.env.GITHUB_TOKEN;
    const headers: HeadersInit = {
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
    };

    if (githubToken) {
      headers["Authorization"] = `Bearer ${githubToken}`;
    }

    const response = await fetch(
      `https://api.github.com/repos/${owner}/${repo}/stats/commit_activity`,
      { headers }
    );

    if (response.status === 202) {
      // GitHub is computing stats - return empty data with retry hint
      return NextResponse.json(
        {
          computing: true,
          message:
            "GitHub is computing statistics. Please retry in a few seconds.",
        },
        { status: 202 }
      );
    }

    if (!response.ok) {
      if (response.status === 403) {
        return NextResponse.json(
          { error: "GitHub API rate limited. Please try again later." },
          { status: 429 }
        );
      }
      if (response.status === 404) {
        return NextResponse.json(
          { error: "Repository not found" },
          { status: 404 }
        );
      }
      throw new Error(`GitHub API error: ${response.status}`);
    }

    const data: Array<{ week: number; total: number; days: number[] }> =
      await response.json();

    // Cache the result
    cache.set(cacheKey, { data, timestamp: Date.now() });

    return NextResponse.json(data, {
      headers: {
        "Cache-Control": "public, max-age=3600, stale-while-revalidate=86400",
      },
    });
  } catch (error) {
    console.error("[GitHub Stats Proxy] Error:", error);
    return NextResponse.json(
      { error: "Failed to fetch contribution data" },
      { status: 500 }
    );
  }
}
