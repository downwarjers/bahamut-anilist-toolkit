import { CONSTANTS } from '../config/constants';
import type { HttpClient } from '../infra/gm/gmHttp';
import type { MappingRepository } from '../infra/storage/mappingRepository';
import type { MappingEntry } from '../schemas/mapping';
import type { SettingsStore } from '../stores/settingsStore';

const REPO_SLUG_RE = /^[^/\s]+\/[^/\s]+$/;

export interface GithubSyncResult {
  repo: string;
  count: number;
}

export class GithubSyncService {
  constructor(
    private readonly http: HttpClient,
    private readonly repo: MappingRepository,
    private readonly settings: SettingsStore,
  ) {}

  isConfigured(): boolean {
    return Boolean(this.settings.githubPat.value.trim() && this.settings.githubRepo.value.trim());
  }

  async syncLocalOverrides(aniListIds?: number[]): Promise<GithubSyncResult> {
    const pat = this.settings.githubPat.value.trim();
    const repoSlug = this.settings.githubRepo.value.trim();

    if (!pat) {
      throw new Error('尚未設定 GitHub Personal Access Token');
    }
    if (!REPO_SLUG_RE.test(repoSlug)) {
      throw new Error('GitHub Repo 格式無效，請使用 owner/repo 格式');
    }

    const localDb = this.repo.getLocalDb();
    const targetSet = aniListIds ? new Set(aniListIds) : null;
    const entries: MappingEntry[] = [];

    for (const [key, value] of Object.entries(localDb)) {
      if (key === '$schema' || typeof value === 'string' || !value) continue;
      if (targetSet && !targetSet.has(value.aniListId)) continue;
      entries.push(value);
    }

    if (entries.length === 0) {
      throw new Error('本地快取中沒有可同步的修正資料');
    }

    const url = `https://api.github.com/repos/${repoSlug}/dispatches`;
    const res = await this.http.request<string>({
      method: 'POST',
      url,
      headers: {
        Accept: 'application/vnd.github+json',
        Authorization: `Bearer ${pat}`,
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      data: JSON.stringify({
        event_type: CONSTANTS.GITHUB_DISPATCH_EVENT,
        client_payload: {
          entries,
        },
      }),
      timeout: 15000,
    });

    if (res.status < 200 || res.status >= 300) {
      if (res.status === 401 || res.status === 403) {
        throw new Error(`GitHub 授權失敗 (${res.status})，請確認 PAT 權限包含 Actions/Contents write`);
      }
      if (res.status === 404) {
        throw new Error(`找不到 Repo (${repoSlug}) 或 PAT 權限不足 (404)`);
      }
      throw new Error(`GitHub API 錯誤 (${res.status} ${res.statusText})`);
    }

    return {
      repo: repoSlug,
      count: entries.length,
    };
  }
}
