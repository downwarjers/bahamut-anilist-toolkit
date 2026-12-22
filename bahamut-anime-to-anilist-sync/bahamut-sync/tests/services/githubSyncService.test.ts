import { beforeEach, describe, expect, it } from 'vitest';
import { CONSTANTS } from '../../src/config/constants';
import { MappingRepository } from '../../src/infra/storage/mappingRepository';
import { GithubSyncService } from '../../src/services/githubSyncService';
import { SettingsStore } from '../../src/stores/settingsStore';
import { InMemoryStorage, MockHttpClient } from '../helpers/mocks';

describe('GithubSyncService', () => {
  let storage: InMemoryStorage;
  let http: MockHttpClient;
  let repo: MappingRepository;
  let settings: SettingsStore;
  let service: GithubSyncService;

  beforeEach(() => {
    storage = new InMemoryStorage();
    http = new MockHttpClient();
    repo = new MappingRepository(storage, http);
    settings = new SettingsStore(storage);
    service = new GithubSyncService(http, repo, settings);
  });

  it('isConfigured returns false by default when PAT is empty', () => {
    expect(service.isConfigured()).toBe(false);
    settings.setGithubPat('github_pat_test');
    expect(service.isConfigured()).toBe(true);
  });

  it('throws when PAT is missing or local DB is empty', async () => {
    await expect(service.syncLocalOverrides()).rejects.toThrow('尚未設定 GitHub');

    settings.setGithubPat('github_pat_test');
    await expect(service.syncLocalOverrides()).rejects.toThrow('沒有可同步的修正資料');
  });

  it('dispatches local entries to GitHub repository_dispatch API', async () => {
    settings.setGithubPat('github_pat_secret');
    settings.setGithubRepo('downwarjers/bahamut-anilist-toolkit');
    repo.upsertEntry({
      aniListId: 12345,
      title: { native: 'テスト作品', romaji: 'Test Work' },
      type: 'TV',
      mappings: { malId: 999 },
      sources: {
        baha: {
          bahaId: 54321,
          episodes: { '1': 11111 },
        },
      },
    });

    http.handler = () => ({
      status: 204,
      statusText: 'No Content',
      responseText: '',
      response: '',
      responseHeaders: '',
    });

    const result = await service.syncLocalOverrides();
    expect(result).toEqual({ repo: 'downwarjers/bahamut-anilist-toolkit', count: 1 });
    expect(http.requests).toHaveLength(1);

    const req = http.requests[0];
    expect(req.method).toBe('POST');
    expect(req.url).toBe('https://api.github.com/repos/downwarjers/bahamut-anilist-toolkit/dispatches');
    expect(req.headers?.Authorization).toBe('Bearer github_pat_secret');

    const body = JSON.parse(req.data ?? '{}') as {
      event_type: string;
      client_payload: { entries: Array<{ aniListId: number }> };
    };
    expect(body.event_type).toBe(CONSTANTS.GITHUB_DISPATCH_EVENT);
    expect(body.client_payload.entries).toHaveLength(1);
    expect(body.client_payload.entries[0].aniListId).toBe(12345);
  });

  it('surfaces clear error message on 401/403 from GitHub API', async () => {
    settings.setGithubPat('bad_pat');
    repo.upsertEntry({
      aniListId: 12345,
      title: { native: 'A', romaji: 'A' },
      type: 'TV',
      mappings: {},
      sources: { baha: { bahaId: 1, episodes: { '1': 10 } } },
    });

    http.handler = () => ({
      status: 403,
      statusText: 'Forbidden',
      responseText: '{}',
      response: '{}',
      responseHeaders: '',
    });

    await expect(service.syncLocalOverrides()).rejects.toThrow('GitHub 授權失敗 (403)');
  });
});
