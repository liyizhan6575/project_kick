# Pitch Pilot 数据 API — v1

> **本文档是英文合同文本 `API.md` 的中文翻译,仅供人阅读。** 两者如有出入,以 `API.md` 和 OpenAPI 文档为准。

以只读 JSON 形式提供 2026 年 FIFA 世界杯全部 104 场比赛的赛事数据,统一建模。

- **Base URL** `https://api.projkick.com/v1`
- **方法** 仅 `GET`
- **机器可读合同** `GET /v1/openapi.json`(OpenAPI 3.1)· 文档见 `/v1/docs`
- **仅限服务端调用。** 见 §2.2

---

## 1. Release 与不可变性

所有数据 URL 都通过一个 **release** 寻址:

```
/v1/releases/{release_id}/matches/M104/stats
/v1/latest/matches/M104/stats        → 302 跳转到当前 release
```

`release_id`(例如 `wc26-1-xg1-xt1`)把**数据、推导规则和每一个模型版本绑定在一起**。这才是响应真正不可变的前提:重新训练模型或修正某场比赛会产生**一个新的 release**,而不会让已有 URL 返回不同的字节。

```
Cache-Control: private, max-age=31536000, immutable      # /v1/releases/…
Cache-Control: private, max-age=300                      # /v1/latest/…  — 永不标记 immutable
```

`GET /v1/releases` 列出所有 release 及其数据、推导规则与模型版本。

**生产环境请固定使用某个 release。** `/v1/latest/` 仅用于探索,它会在不通知的情况下变动。

---

## 2. 通用约定

### 2.1 版本

| 版本 | 位置 | 何时变更 |
|---|---|---|
| API 合同 | 路径中的 `/v1` | 破坏性结构变更 → `/v2`,`/v1` 继续提供 |
| Release | `/releases/{release_id}` | 数据修正、规则调整或模型重训 |

**新增枚举成员属于破坏性变更**,而不是增量变更 —— 它会破坏穷举式的生成代码解码器,而生成客户端正是我们的主要消费方。新增成员需要新的 API 版本。**新增接口**则是安全的增量变更。废弃会同时给出 OpenAPI `deprecated` 标记以及 `Deprecation` / `Sunset` 响应头,并保证至少 12 个月的重叠期。

### 2.2 鉴权 —— 仅限服务端调用

```
Authorization: Bearer <your key>
```

> **切勿把这个 key 放进客户端代码。** 不要放在浏览器 JavaScript、移动端打包产物或生成的前端源码里。这个 key 标识一个被授权方,并授予受许可数据的访问权限;**key 泄露即是一次授权事故**。
>
> **浏览器 CORS 被刻意拒绝。** 本 API 不返回 `Access-Control-Allow-Origin`,因此浏览器直连会失败。请从你的后端调用,再由后端向前端提供服务。

`401` 缺失或格式错误 · `403` key 有效但你的套餐不含该资源。

### 2.3 标识符

四个彼此不同的概念。**把它们混用是最常见的集成错误:**

| 字段 | 作用域 | 保证 |
|---|---|---|
| `event_id` | 全库 | **同一个源事件的所有表示共享它。** 描述同一次射门的 moment 和 map 点带有相同的 `event_id`。这是跨资源的 join key。 |
| `action_id` | 全库 | 不透明,跨 release 稳定。标识某个动作集合中的一行。**不由 sequence 派生。** |
| `row_id` | 全库 | 当一个事件产生多行时(例如一次对抗的两个参与方),每行各不相同。 |
| `event_sequence` | 单场 + 单 release | **仅在一个 release 内**的排序。不保证跨 release 稳定,在**过滤后的响应中也不保证连续**。 |

所有 id 均为字符串,任何客户端都不会触及 JavaScript 安全整数上限。

**数组一律按 `event_sequence` 升序返回。** 排序用它,关联用 `event_id`。

### 2.4 时间

| 字段 | 类型 | 用途 |
|---|---|---|
| `period` | int `1`–`4` | 1 = 上半场 · 2 = 下半场 · 3 = 加时上半场 · 4 = 加时下半场 |
| `period_sec` | int | **本节**开球以来的秒数 |
| `display_clock` | string | **仅供展示** |

> **`display_clock` 和 `period_sec` 在一场比赛内都不唯一。** 上半场会越过 45:00 进入补时,而下半场的显示又从 45:00 重新开始,两个半场都会出现 45:00–50:00 之间的标签;另外,一场比赛本来就会在同一秒内记录多个事件。实测:**17.7% 的事件与另一个事件共享 `(period, display_clock)`,同样的 17.7% 共享 `(period, period_sec)`。**
>
> **`event_sequence` 是唯一的排序键,`event_id` 是唯一的关联键。** `period_sec` 用于时间过滤和视频对齐,**不要**用于排序或关联;`display_clock` 仅供展示。

**与视频对齐。** 记录每一节开球时对应的视频秒数:

```
video_sec = period_kickoff_video_sec[period] + period_sec
```

由于 `period_sec` 每节重新计时,每节只需一个偏移量。我们无法提供这些偏移量 —— 它们取决于你自己的录像文件。

点球大战**从不**作为事件下发,其结果只出现在 `score.shootout` 中。

### 2.5 `span` 时间过滤

`full`(默认)· `1H` `2H` `ET1` `ET2` · `P{n}:MM:SS-MM:SS`

自定义窗口必须指明是哪一节,例如 `P2:10:00-25:00`。裸的 `MM:SS-MM:SS` 无法确定节次,返回 `400 bad_request`。对没有加时的比赛请求 `ET1` 返回 `400 period_not_played`。

**所有区间都是左闭右开 `[start, end)`。** 正好落在边界上的事件归入后一个窗口。

### 2.6 `bucket` 时间序列

`/stats` 接受 `?bucket=1m|5m|15m`:

```jsonc
"items": [
  { "side": "home",
    "bucket": { "period": 1, "start_sec": 0, "end_sec": 300, "duration_sec": 300 },
    "shots": 2, "possession_pct": 58.1 }
]
```

分桶以每节开球为基准对齐,**不跨节**;每节最后一个桶较短,并如实报告其 `duration_sec`。**计数类字段可以跨桶求和,百分比和均值不可以。** 每个字段的聚合规则在 OpenAPI 描述中给出。

### 2.7 坐标系

坐标为 **两轴均 `[0, 100]`,且对两队都是"进攻方向相对"的**,与数据提供方原始口径一致:

- **`x = 0`** 是本队自己的球门线,**`x = 100`** 是本队进攻的球门线。**两队、两个半场都如此。**
- **`y = 0`** 是从该进攻方向看的**右侧边线**(靠近转播摄像机的一侧);**`y = 100`** 为左侧。

> **这是一次旋转,而不是镜像。** 整个坐标系都是进攻方向相对的 —— **两个轴都是**,不只是 `x`。比较两队时**不要只翻转 `x`**,那会把球员放到错误的边路上。

换算成米时按 105 × 68 m 的名义球场尺寸计算。实际场地尺寸因球场而异,本 API 不建模。

**`goal_y` / `goal_z` 是另一套坐标系** —— 表示射门穿过球门线的位置,从射手视角出发,有自己独立的 `0–100` 刻度。球门只占其中很窄的一段:实测 `goal_y ∈ [45.5, 54.7]`,`goal_z ∈ [0.6, 36.1]`。若按完整 0–100 轴渲染,画出的球门会比实际宽约 11 倍。**切勿与 `x`/`y` 混用。**

### 2.8 null 与解析状态

只有在"不适用"含义明确时,字段才为 `null`。当一个值可能是**缺失**而非**不适用**时,会有一个伴随字段说明是哪一种:

```jsonc
{ "receiver_id": null, "receiver_resolution": "not_applicable" }  // 这脚传球没有成功
{ "receiver_id": null, "receiver_resolution": "unresolved" }      // 传球成功,但接球人无法确定
```

每个可解析的身份字段(`receiver_id`、`opponent_player_id`、`set_up_by_player_id`)都带有 `*_resolution` 伴随字段。**因套餐限制而不提供的字段,会从该套餐的 schema 中整体缺席,而不是返回 `null`。**

### 2.9 错误

```jsonc
{ "error": { "code": "period_not_played",
             "message": "M001 had no extra time; span 'ET1' is not available",
             "parameter": "span", "retryable": false, "request_id": "req_01J8…" } }
```

| 状态码 | `code` |
|---|---|
| `400` | `bad_request` · `conflicting_parameters` · `period_not_played` |
| `401` | `unauthorized` |
| `403` | `forbidden` · `plan_required` |
| `404` | `not_found` · `player_not_in_match` |
| `429` | `rate_limited` |
| `5xx` | `internal` |

### 2.10 查询语义

`type` 与 `family` 均可重复传入(`?type=goal&type=own_goal`)。两者组合时为 **AND**。同时传入 `side` 和属于另一方的 `player_id`,返回 `400 conflicting_parameters`。

---

## 3. 套餐

| | Standard | Elite |
|---|:--:|:--:|
| Catalogue · Metrics · Maps · Grids · Profiles | ✅ | ✅ |
| Moments —— `goal` `chance` `discipline` `structure` | ✅ | ✅ |
| Moments —— `duel` `save` `mistake` `pattern` | — | ✅ |
| Moment importance 重要度 | — | ✅ |
| 按球员的动作集合 | — | ✅ |
| 传球网络(带球员身份的位置) | — | ✅ |
| `xg` · `xt` | — | ✅ |

### 分层边界,直说

> **Standard 提供的是公开赛后报告里就有的内容;Elite 提供的是公开渠道拿不到的细粒度动作数据。**

进球、红黄牌、换人和射门,FIFA 和各大媒体本来就免费公开 —— Standard 包含它们,**并带球员身份**,因为藏起来并不能保护任何东西。而传球、对抗、接球和防守动作在任何免费渠道都拿不到。**每队每场约 900 次传球、150 次对抗**,这个量级才是 Elite 真正出售的东西。

我们**不声称** Standard 能阻止你把球员和位置关联起来:`/moments` 里的进球和 `/maps/shots` 里的射门**刻意共享同一个 `event_id`**,就是为了让你能关联。边界在于 **Standard 描述哪些事件**,而不在于能否关联。

### 数据来源分级(provenance)

每个字段在 OpenAPI 文档中都带 `x-pitchpilot-provenance`,并同时写进字段描述(许多代码生成器会丢弃扩展字段):

| 取值 | 含义 | 套餐 |
|---|---|---|
| `observed` | 源数据中直接记录 | Standard |
| `provider_qualified` | 数据提供方打的标记 | Standard |
| `deterministically_derived` | 按已公开规则计算得出 | Standard |
| `inferred` | 源数据没有该事件,由我们重建 | Standard,且**always 标注** |
| `modelled` | 模型输出 | **仅 Elite** |

`GET /v1/field-definitions` 以程序可读方式返回同一份目录。**不要默认 Standard 字段就是直接观测值** —— 带球、progressive 判定、传球流向和 pattern 类 moment 都是推导或推断得来的。

---

## 4. Catalogue 目录

### `GET /matches`

```jsonc
{
  "schema_version": "1.0", "release_id": "wc26-1-xg1-xt1", "count": 104,
  "items": [
    {
      "match_id": "M088",
      "stage": "round-of-32", "group": null, "status": "finished",
      "kickoff_utc": "2026-07-03T18:00:00Z",
      "kickoff_local": "2026-07-03T13:00:00-05:00",
      "venue_timezone": "America/Chicago",
      "home": { "team_id": "bl4fd8cxe6kjvjx8br82gkhnq", "name": "Australia", "name_zh": "澳大利亚" },
      "away": { "team_id": "3669sbeijslw88073qlw1cbcp", "name": "Egypt",     "name_zh": "埃及" },
      "score": {
        "after_regulation":         { "home": 1, "away": 1 },
        "after_extra_time":         { "home": 1, "away": 1 },
        "shootout":                 { "home": 2, "away": 4 },
        "final_excluding_shootout": { "home": 1, "away": 1 }
      },
      "statistical_result": "draw",
      "tie_winner_side": "away",
      "decided_by": "shootout",
      "venue": { "stadium": "AT&T Stadium", "city": "Arlington", "region": "Texas",
                 "country": "United States" }
    }
  ]
}
```

> **回答"谁赢了?"请用 `tie_winner_side ?? statistical_result`。** 点球大战在官方口径下是**平局**:上例 M088 记录为 1–1,埃及以 4–2 赢下点球大战。`statistical_result` 是官方比赛结果;只有点球决胜时 `tie_winner_side` 才非 `null`。
>
> 这里**没有** `advancing_side` 字段 —— 在决赛中它毫无意义,因为冠军并不"晋级"到任何地方。

`after_regulation` 是常规时间结束时的比分,在加时决胜的比赛中与 `after_extra_time` 不同。**2026 年决赛最终 1–0,但 90 分钟时是 0–0。**

### `GET /teams` · `GET /players` · `GET /releases` · `GET /field-definitions`

扁平索引,无需遍历全部比赛即可发现实体。

### `GET /matches/{match_id}`

```jsonc
{
  "match_id": "M088",
  "duration": {
    "period_elapsed_sec":   { "1": 3000, "2": 3000, "3": 900, "4": 1020 },
    "total_elapsed_sec": 7920,
    "final_display_clock": "122:00"
  },
  "lineups": {
    "home": {
      "formation": "4-2-3-1",
      "substitutes": [
        { "player_id": "p4471", "name": "M. Ryan", "shirt": 1, "position": "GK",
          "representing_team": "Australia", "started": false,
          "on_period": 4, "on_period_sec": 780, "off_period": null, "off_period_sec": null,
          "minutes_played": 1, "elapsed_on_pitch_sec": 199, "captain": false }
      ]
    }
  }
}
```

> **我们发布两个时长字段,它们衡量的是不同的东西。**
>
> | 字段 | 含义 | 用途 |
> |---|---|---|
> | `minutes_played` | **惯例**上的出场分钟数 —— 按各节的名义时长计算,**不计补时** | 计算速率,以及与其他数据商对比 |
> | `elapsed_on_pitch_sec` | **真实**在场秒数,**包含补时** | 需要真实时长的场景 |
>
> 两者差距比想象中大:一场进入加时的比赛,惯例上是 **120 分钟**,但实际比赛时间约 **140 分钟** —— 2026 年决赛四节分别为 49′ + 53′ + 18′ + 20′。`per_90` 使用 `minutes_played`,这样我们的速率才与公开数据表一致,而不会**低约 14%**。
>
> 在补时阶段替补登场的球员按惯例记为 **1 分钟**,即使按算式结果为 0。`final_display_clock` 是转播时钟标签,**根本不是时长**,绝不可用它推导速率。

`representing_team` 是球员所代表的球队。本 API 不单独给出国籍字段。

---

## 5. Metrics 指标

### `GET /matches/{match_id}/stats`
`?span=` · `?bucket=` · `?side=`

不传 `side` 时返回**两队**。

```jsonc
{ "match_id": "M104", "span": "full", "count": 2,
  "items": [
    { "side": "home", "team_id": "eh7yt…",
      "possession_pct": 64.6,
      "passes": 905, "passes_completed": 792, "pass_accuracy_pct": 87.5,
      "shots": 20, "shots_on_target": 12, "shots_blocked": 3, "goals": 1,
      "fouls_committed": 21, "yellow_cards": 0, "red_cards": 0 }
  ] }
```

三个极易被误读、因此刻意分开命名的字段:

| 字段 | 含义 |
|---|---|
| `shots_blocked` | **本队**被对手封堵掉的射门数 |
| `shots_blocked_by_team` | **本队球员**封堵掉的射门数 —— 是另一个数字 |
| `tackles_possession_won` | 抢断后**本队拿到球权**的次数。少于数据商标记的"成功抢断",后者也把球出界算作成功。`tackles_attempted` 是其分母。 |

### `GET /matches/{match_id}/player-stats`
`?span=` · `?side=` · `?player_id=`

返回的是**统计数据,不是出场名单** —— 名单在比赛资源的 `lineups` 里。`passes_completed` 是次数,`pass_accuracy_pct` 是百分比,**没有任何字段把两者混在一起**。

> **我们的传球统计与 FIFA 官方报告采用不同的记录口径。** 与全部 104 份官方赛后报告(PMSR)对比,我们的**传球尝试数高约 5%**(中位数 +4.78%),**传球成功数高约 1.7%**,因此 `pass_accuracy_pct` 比官方数字**低约 2.8 个百分点** —— 全赛事 83.33% 对 86.17%。这是**口径差异,不是任何一方的错误**。详见 §11。

---

## 6. Moments 关键事件

### `GET /matches/{match_id}/moments`
`?type=` · `?family=`

```jsonc
{ "items": [
  { "moment_id": "mom_M088_0041", "event_id": "evt_M088_000412", "event_sequence": 412,
    "type": "goal", "family": "goal",
    "period": 1, "period_sec": 744, "display_clock": "12:24",
    "clip_start_period_sec": 736, "clip_end_period_sec": 749,
    "team_id": "3669sbeijslw88073qlw1cbcp", "side": "away",
    "participants": [ { "role": "scorer", "player_id": "p481449" } ],
    "detail": { "body_part": "head", "big_chance": false } } ] }
```

`participants` 显式给出每个角色(`scorer`、`assister`、`fouled`、`carded`、`substituted_on`、`substituted_off` 等),**语义永远不依赖字段位置**。

`clip_*` 是以比赛时间表示的**建议**剪辑窗口,已做前后留白。**它们不是视频时间偏移** —— 见 §2.4。

| Family | Types | 套餐 |
|---|---|---|
| `goal` | `goal` · `own_goal` · `penalty_scored` | Standard |
| `chance` | `big_chance` · `shot_on_target` · `shot_off_target` · `woodwork` · `penalty_missed` | Standard |
| `discipline` | `yellow_card` · `second_yellow` · `red_card` · `penalty_awarded` | Standard |
| `structure` | `kickoff` · `half_time` · `full_time` · `et_half_time` · `et_full_time` · `substitution` | Standard |
| `duel` | `aerial_win` · `tackle_win` · `take_on_win` · `interception` · `block` · `offside_won` | **Elite** |
| `save` | `save` · `big_save` · `penalty_saved` · `claim` · `punch` · `smother` | **Elite** |
| `mistake` | `error` · `error_leading_to_shot` · `error_leading_to_goal` | **Elite** |
| `pattern` | `counter_attack` · `press_win` · `sustained_attack` · `set_piece_chance` | **Elite** |

各 type 互斥 —— 一个进球只出现一次,要么是 `goal`,要么是 `penalty_scored`,不会两者都有。Standard 每场约返回 **57** 条 moment,Elite 约 **222** 条。

### `GET /matches/{match_id}/moment-importance` —— Elite

```jsonc
{ "recipe": { "formula": "0.5*goal + 0.25*min(xg/0.4,1) + 0.15*min(xt_delta/0.1,1) + 0.10*leverage",
              "leverage": "比分有多接近,再按发生得有多晚加权:最后十分钟内一球分差时为 1.0,四球分差或第 20 分钟以前衰减为 0.0",
              "range": [0, 1], "model": "importance-wc26@1.0" },
  "items": [ { "moment_id": "mom_M088_0041", "importance": 0.87,
               "signals": { "xg": 0.31, "xt_delta": 0.19, "leverage": 0.44 } } ] }
```

**配方是公开的,你可以复现它,也可以忽略它。** 输入、权重和取值范围都写明,`signals` 返回每个分量。我们**不提供**球员评分、综合表现分或百分位包装。

之所以独立成一个资源,是为了让 `/moments` 对所有套餐返回完全相同的表示。

---

## 7. Maps 与 Grids 空间数据

球队级别的空间数据,**不带球员身份**。

### `GET /matches/{match_id}/maps/shots`(每种 map 一个独立路径)

每种 map 都是**独立路径**,拥有各自的 schema 和生成出来的返回类型:

```
/maps/shots            /maps/chance-creation   /maps/crosses
/maps/box-entries      /maps/final-third-entries
/maps/progressive-passes  /maps/progressive-carries  /maps/take-ons
/maps/ball-wins        /maps/losses            /maps/tackles
/maps/duels            /maps/defensive-actions /maps/fouls   /maps/press
/maps/corners          /maps/free-kicks        /maps/throw-ins
/maps/average-positions
```

```jsonc
{ "map": "shots", "span": "full", "count": 2,
  "items": [
    { "side": "home", "team_id": "bl4fd8…",
      "points": [
        { "event_id": "evt_M088_000138", "event_sequence": 138,
          "period": 1, "period_sec": 251, "display_clock": "04:11",
          "x": 75.0, "y": 46.6, "end_x": null, "end_y": null,
          "outcome": "woodwork",
          "detail": { "on_target": false, "in_box": true, "body_part": "right_foot",
                      "big_chance": false, "goal_y": null, "goal_z": null,
                      "counts_toward_team_shots": true } } ] } ] }
```

> **判断是否射正请用 `on_target`,而不是看有没有 `goal_y`/`goal_z`。** 被封堵的射门根本没有越过球门线,这两个字段为 `null` —— 用球门坐标反推"射正"会让数量虚高约一倍。

`counts_toward_team_shots` 逐行说明该次射门是否计入 `/stats.shots`。**乌龙球出现在这里,但不计入那里**,这与通行口径一致。

**progressive(向前推进)** 指球朝对方球门方向推进:**本方半场 ≥ 10 m,对方半场 ≥ 5 m**,或带球进入禁区且有任何向前推进,单位为米。其他数据商采用不同阈值,总量**不可直接比较**。

**带球(carries)是 `inferred` 推断出来的** —— 源数据中没有带球事件。我们根据一个动作结束到本队下一个动作开始之间的间隙重建,**且只重建 progressive 带球**,路径名即由此而来。

### `GET /matches/{match_id}/grids/touches`(每种 grid 一个独立路径)

`/grids/touches` · `/grids/zone-control` · `/grids/pass-flow` · `/grids/xt-gain`(Elite)

```jsonc
{ "grid": "touches", "dimensions": { "x_bins": 12, "y_bins": 8 },
  "cell_type": "count", "unit": "touches", "null_means": "no events in cell",
  "count": 2,
  "items": [ { "side": "home", "total": 1834, "cells": [[12, 31, 44, 51, 60, 44, 30, 11]] } ] }
```

`cells[x_index][y_index]`,`x_index = 0` 位于本队自己的球门线一侧,分箱边界均匀。每种 grid 都声明自己的 `cell_type` 和 `unit`;**计数网格与占比网格不可互换**。`zone-control` 的每个格子是 `[0,1]` 的占比,两队在同一格子上相加为 1;`xt-gain` 的格子是**有符号**的。

### `GET /matches/{match_id}/pass-network` —— Elite

节点带有球员身份的位置,因此属于 Elite。
`completed_pass_involvements` 统计该球员**传出或接到的成功传球次数**,**不是触球数**。

---

## 8. Profiles 概览

### `GET /players/{player_id}`

```jsonc
{ "player_id": "p146941", "name": "L. Messi",
  "team": { "team_id": "ak48…", "name": "Argentina", "name_zh": "阿根廷" },
  "representing_team": "Argentina", "shirt": 10, "position": "AM",
  "tournament": { "matches_played": 7, "matches_started": 7,
                  "elapsed_on_pitch_sec": 37800,
                  "goals": 4, "assists": 3, "shots": 22 },
  "per_90": { "denominator_sec": 37800, "goals": 0.57, "assists": 0.43, "shots": 3.14 },
  "matches": [] }
```

`per_90` **自带分母**,因此每个速率都可核验;它只覆盖计数类字段 —— 百分比出现在 `tournament` 中,绝不出现在这里。当 `elapsed_on_pitch_sec` 为 `0` 时,所有速率为 `null`,**既不是 0 也不是无穷大**。

**我们不做任何最低出场时间过滤。** 那是你的编辑判断,不是我们的。**一名只踢了 10 分钟并进球的替补,会显示为每 90 分钟 9.0 球** —— 排序前请先看 `denominator_sec`。

### `GET /teams/{team_id}`

比赛行使用 `goals_for` / `goals_against` 与 `statistical_result_for_team`,**绝不使用没有方向的比分对**。`decided_by` ∈ `regulation` · `extra_time` · `shootout`;`tie_winner_side` 给出点球大战的胜者。

---

## 9. 动作集合 —— Elite

八个路径,每个都是独立操作、独立 schema:

```
/matches/{match_id}/actions/passes                ?player_id= ?span= ?side=
/matches/{match_id}/actions/receptions
/matches/{match_id}/actions/progressive-carries
/matches/{match_id}/actions/take-ons
/matches/{match_id}/actions/shots
/matches/{match_id}/actions/duels
/matches/{match_id}/actions/defensive-actions
/matches/{match_id}/actions/goalkeeping-actions
```

`player_id` 可选 —— 不传即返回全场所有球员,每行都带 `player_id`。每个集合在 schema 中声明 `maxItems`;目前都不需要分页。

### 覆盖范围 —— 这些集合**不是**什么

它们是**精选的持球与防守动作集合**,不是完整事件流:

| 源事件族 | 状态 |
|---|---|
| 传球、射门、抢断、拦截、解围、球权回收、封堵、争顶、过人、门将动作 | **包含** |
| 带球 | **推导** —— 推断得出,且仅 progressive |
| 接球 | **推导** —— 由成功传球解析得出 |
| 犯规、红黄牌、换人、越位、失误 | **不在这些集合中** —— 见 `/moments` |
| 非 progressive 带球、逼抢、无球跑动 | **不可得** —— 源数据中不存在 |

### 公共字段

`action_id` · `row_id` · `event_id` · `event_sequence` · `player_id` · `team_id` · `side` · `period` · `period_sec` · `display_clock` · `x` · `y` · `end_x` · `end_y` · `outcome` · `possession_id`

xT **只适用于动作同时有起点和终点的集合** —— `passes`、`progressive-carries`、`take-ons`。在 `shots`、`receptions`、`duels`、`defensive-actions`、`goalkeeping-actions` 的 schema 中**整体缺席**:

| 字段 | 定义 |
|---|---|
| `xt_start`, `xt_end` | 两端的网格值 |
| `raw_xt_delta` | **恒等于** `xt_end − xt_start` |
| `credited_xt_delta` | `possession_retained ? raw_xt_delta : 0`。**可能为负。** |
| `possession_retained` | 两者不同的原因 |

> **请聚合 `credited_xt_delta`。** 一脚向前的长传即使丢失球权也会抬高位置价值 —— 直接对 `raw_xt_delta` 求和,会让盲目解围排在真正推进之上。`raw_xt_delta` 的存在是为了让算式可核验。

### `passes` 示例

```jsonc
{ "action_id": "act_M104_9f3c21", "row_id": "row_M104_9f3c21",
  "event_id": "evt_M104_001284", "event_sequence": 1284, "player_id": "p146941",
  "period": 2, "period_sec": 782, "display_clock": "58:02",
  "x": 41.2, "y": 63.8, "end_x": 58.9, "end_y": 71.4,
  "outcome": "complete",
  "xt_start": 0.0134, "xt_end": 0.0201,
  "raw_xt_delta": 0.0067, "credited_xt_delta": 0.0067, "possession_retained": true,
  "detail": { "length_m": 19.34, "angle_rad": 0.42,
              "receiver_id": "p224444", "receiver_resolution": "resolved",
              "set_piece": null, "shot_assist_kind": "none",
              "is_cross": false, "is_long_ball": false, "is_through_ball": false,
              "is_blocked": false, "is_progressive": true, "is_into_box": false } }
```

**`shot_assist_kind`**(`none` · `non_goal` · `goal`)取代了此前两个互斥布尔值 —— 后者极易被重复计数。传球导致射门为 `non_goal`,导致进球为 `goal`,**射门助攻是两者之和**。

### 其余七个

`receptions` —— 仅由**成功传球**解析得出,是**下限**,不是触球数。
`progressive-carries` · `take-ons` —— 拆开,因为单一 `carries` 集合只会包含 progressive 带球,却用一个暗示"全部带球"的名字。每行给出 `carry_credited_by`(`distance` 或 `box_entry`)。
`shots` —— 增加 `on_target`、`in_box`、`body_part`、`big_chance`、`phase`、`goal_y`/`goal_z`、`assist_type`、`set_up_by_player_id`(含 `_resolution`)、`xg`,以及 **`xg_method`**(`model` 或 `fixed_penalty` —— 点球取固定值,不继承模型出处)。
`duels` —— 每行是**参与方视角**。同一次对抗的两行共享 `duel_id`,`x` 互为镜像。**不要把两队相加。**
`defensive-actions` —— `action_kind` 标明具体是哪一种。
`goalkeeping-actions` —— 仅门将;封堵射门的非门将球员出现在 `defensive-actions`。

`opponent_player_id` 恒指**该动作对面的对方球员** —— 抢断时是持球人,争顶时是另一名争顶者,扑救时是射手 —— 并带 `opponent_resolution`。

---

## 10. 限流

```
X-PitchPilot-RateLimit-Requests: limit=300, remaining=284, reset=41
X-PitchPilot-RateLimit-Matches:  limit=20,  remaining=17,  reset=52140
```

采用厂商前缀而非尚未定稿的标准草案,以免客户端误按 `RateLimit-*` 语义解读。

| 套餐 | 请求/分钟 | 每日不同比赛数(UTC) |
|---|---:|---:|
| Standard | 600 | 不限 |
| Elite | 300 | 20 |

比赛配额在某个 UTC 日内**首次对该场比赛**返回 `2xx` 的 Elite 动作集合、Elite moment 族或传球网络时扣减。`304`、`4xx`、`5xx` 消耗请求配额,但**从不**消耗比赛配额。Catalogue、Metrics、Maps、Grids 和 Profiles 永不消耗它。`429` 响应体会指明是哪个策略耗尽。

如需整库批量交付,请联系我们。

---

## 11. 数据说明

**来源。** Opta / Stats Perform 赛事事件数据,已取得 2026 年世界杯授权。本 API 输出的再分发受你的协议约束。

**模型。** `xg`、`xt` 和 `importance` 是模型输出,**不是观测值**。每一项都在 release 中带有模型 id 与版本。点球的 `xg` 是固定常数,由 `xg_method` 标明。

**覆盖度。** 全部 104 场。接球人解析在约 **99.7%** 的成功传球上成功,其余为 `receiver_resolution: "unresolved"`。

**传球统计与 FIFA 官方报告存在口径差异。** 与全部 104 份 PMSR 对比:

| | 我们 | FIFA | 差异 |
|---|---:|---:|---|
| 传球尝试 | 106,490 | 101,220 | **每场平均 +5.06%**(中位数 +4.78%,标准差 1.98pp) |
| 传球成功 | 88,735 | 87,218 | +1.71% |
| 成功率 | 83.33% | 86.17% | **−2.84 pp** |

该差异是**单向的**(104 场中 0 场为负),在控球比例上**分布均匀**(低控球方 +5.23%,高控球方 +5.05%),并且集中在**未成功**的传球上。我们调查过能否通过修改规则对齐:没有任何符合定义的排除规则能消除它,而任何能消除它的规则都会**破坏本已完全吻合的那一支球队**。根本原因是上游**逐事件的记录判断** —— 一次拼抢中的触球是否被记录为一次传球尝试 —— 而不是任何一方可以采用的计数规则。

**两个数字都没有错。** 我们的数据内部一致且经过独立核对:传球总数与我们的球员账本在 **942/942** 条球员-比赛记录上完全吻合。我们**不会**为了对齐外部数字而缩放计数 —— 那等于凭空捏造一个数,并破坏上述核对关系。

如果你的产品会与 FIFA 公布的数字对比,请**预期这一偏移,并把它当作数据的属性而非缺陷**。

**刻意不一致的计数。** 集合长度并不等于头条统计值 —— 乌龙球、对抗参与行、接球下限各有已说明的原因。**每一种情况都带有结构化标记**(`counts_toward_team_shots`、`duel_id`、`receiver_resolution`),而不是指望你读到这一段。
