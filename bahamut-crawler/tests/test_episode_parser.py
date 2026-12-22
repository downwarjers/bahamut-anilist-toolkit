from src.bahamut_client import (
    parse_acg_detail_html,
    parse_anime_list_html,
    parse_episode_items_from_html,
    parse_new_arrive_from_html,
    parse_season_sections_from_html,
)
from src.models import FuzzyDate, PageEpisodeItem, SeasonSection


def test_parse_episode_items_integers_decimals_and_ova():
    html = """
    <html>
      <head><title>進撃の巨人 [12.5] 線上看 - 巴哈姆特動畫瘋</title></head>
      <body>
        <a href="https://acg.gamer.com.tw/acgDetail.php?s=953">作品資料</a>
        <section class="season">
          <ul>
            <li><a href="?sn=11590">1</a></li>
            <li><a href="?sn=11601">12</a></li>
            <li class="playing"><a href="?sn=11602">12.5</a></li>
            <li><a href="animeVideo.php?sn=11603&foo=bar">13</a></li>
            <li><a href="?sn=33766">OVA</a></li>
          </ul>
        </section>
      </body>
    </html>
    """
    items, baha_id, title_ep = parse_episode_items_from_html(html)
    assert baha_id == 953
    assert title_ep == 12.5
    assert items == [
        PageEpisodeItem(sn=11590, label="1", numeric_ep=1, is_decimal=False),
        PageEpisodeItem(sn=11601, label="12", numeric_ep=12, is_decimal=False),
        PageEpisodeItem(sn=11602, label="12.5", numeric_ep=12.5, is_decimal=True),
        PageEpisodeItem(sn=11603, label="13", numeric_ep=13, is_decimal=False),
        PageEpisodeItem(sn=33766, label="OVA", numeric_ep=None, is_decimal=False),
    ]


def test_parse_episode_items_prefers_playing_ul():
    html = """
    <section class="season">
      <ul>
        <li><a href="?sn=1001">1</a></li>
      </ul>
      <ul>
        <li class="playing"><a href="?sn=2001">1</a></li>
        <li><a href="?sn=2002">2</a></li>
      </ul>
    </section>
    """
    items, _, _ = parse_episode_items_from_html(html)
    assert [ep.sn for ep in items] == [2001, 2002]


def test_parse_acg_detail_html():
    html = """
    <div class="ACG-info-container">
      <h2>舞-HiME</h2>
      <h2>Mai-HiME</h2>
    </div>
    <ul class="ACG-box1listA">
      <li>當地首播：2004-09-30</li>
      <li>台灣首播：2006-01-01</li>
    </ul>
    <ul class="ACG-box1listB">
      <li>官方網站：<a href="https://acg.gamer.com.tw/out.php?url=https%3A%2F%2Fwww.sunrise-inc.co.jp%2Fmy-hime%2F">官網</a></li>
    </ul>
    """
    data = parse_acg_detail_html(html, baha_id=331)
    assert data.baha_id == 331
    assert data.name_jp == "舞-HiME"
    assert data.name_en == "Mai-HiME"
    assert data.date_jp == FuzzyDate(2004, 9, 30)
    assert data.date_tw == FuzzyDate(2006, 1, 1)
    assert data.site == "sunrise-inc.co.jp"


def test_parse_anime_list_html():
    html = """
    <div class="theme-list-block">
      <a class="theme-list-main" href="animeRef.php?sn=112233">
        <p class="theme-name">葬送的芙莉蓮</p>
        <p class="theme-time">年份：2023/09</p>
        <span class="theme-number">共28集</span>
      </a>
    </div>
    <div class="page_number">
      <a href="?page=1">1</a>
      <a href="?page=12">12</a>
    </div>
    """
    items, max_page = parse_anime_list_html(html)
    assert max_page == 12
    assert len(items) == 1
    assert items[0].sn == 112233
    assert items[0].title == "葬送的芙莉蓮"
    assert items[0].release_year == 2023
    assert items[0].release_month == 9
    assert items[0].episode_text == "共28集"


def test_parse_season_sections_from_html_multi_blocks():
    html = """
    <html>
      <body>
        <a href="https://acg.gamer.com.tw/acgDetail.php?s=12345">作品資料</a>
        <section class="season">
          <p>本篇</p>
          <ul>
            <li class="playing"><a href="?sn=11590">1</a></li>
            <li><a href="?sn=11591">2</a></li>
          </ul>
          <p>特別篇</p>
          <ul>
            <li><a href="?sn=33766">1</a></li>
            <li><a href="?sn=33767">2</a></li>
          </ul>
          <p>中文配音</p>
          <ul>
            <li><a href="?sn=44001">1</a></li>
          </ul>
        </section>
      </body>
    </html>
    """
    sections, baha_id, _ = parse_season_sections_from_html(html)
    assert baha_id == 12345
    assert len(sections) == 3
    assert sections[0] == SeasonSection(
        label="本篇",
        episodes=[
            PageEpisodeItem(sn=11590, label="1", numeric_ep=1, is_decimal=False),
            PageEpisodeItem(sn=11591, label="2", numeric_ep=2, is_decimal=False),
        ],
    )
    assert sections[1] == SeasonSection(
        label="特別篇",
        episodes=[
            PageEpisodeItem(sn=33766, label="1", numeric_ep=1, is_decimal=False),
            PageEpisodeItem(sn=33767, label="2", numeric_ep=2, is_decimal=False),
        ],
    )
    assert sections[2] == SeasonSection(
        label="中文配音",
        episodes=[
            PageEpisodeItem(sn=44001, label="1", numeric_ep=1, is_decimal=False),
        ],
    )


def test_parse_new_arrive_from_html():
    html = """
    <div id="blockAnimeOther" class="animate-theme-list">
      <a href="animeRef.php?sn=99999" class="theme-list-main">
        <p class="theme-name">不應被抓到的其他區塊</p>
      </a>
    </div>
    <div id="blockAnimeNewArrive" class="animate-theme-list">
      <div class="theme-title-block"><h1 class="theme-title">新上架</h1></div>
      <div class="theme-list-block">
        <a href="animeRef.php?sn=114262" class="theme-list-main">
          <div class="theme-info-block">
            <p class="theme-name">忍者亂太郎 第 30 季</p>
            <div class="theme-detail-info-block">
              <p class="theme-time">上架日：12/18</p>
              <span class="theme-number">共75集</span>
            </div>
          </div>
        </a>
        <a href="animeRef.php?sn=114263" class="theme-list-main">
          <div class="theme-info-block">
            <p class="theme-name">CLANNAD ～After Story～</p>
            <div class="theme-detail-info-block">
              <p class="theme-time">上架日：12/11</p>
              <span class="theme-number">共25集</span>
            </div>
          </div>
        </a>
        <a href="animeRef.php?sn=114258" class="theme-list-main">
          <div class="theme-info-block">
            <p class="theme-name">歡迎光臨遊之家！ from YU-HACHi</p>
            <div class="theme-detail-info-block">
              <p class="theme-time">最近更新：12/04</p>
              <span class="theme-number">共9集</span>
            </div>
          </div>
        </a>
      </div>
    </div>
    """
    items = parse_new_arrive_from_html(html)
    assert [(i.sn, i.title, i.episode_text) for i in items] == [
        (114262, "忍者亂太郎 第 30 季", "共75集"),
        (114263, "CLANNAD ～After Story～", "共25集"),
        (114258, "歡迎光臨遊之家！ from YU-HACHi", "共9集"),
    ]
    assert parse_new_arrive_from_html("<html><body></body></html>") == []
