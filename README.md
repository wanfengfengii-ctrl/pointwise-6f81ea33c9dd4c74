# 公益讲座无障碍转播服务

社区讲座小组根据议程定版，再由值班员开场和调背景。甲乙口述席按拍交付口述，混音员推进背景实播，收场员用实播册核对每拍增益和来源。口述与混音分别使用自己的 SQLite 库，两个 HTTP 服务都只侦听本机环回地址。拍和档位是合成业务数据。

## 运行

需要 Python 3.11 标准库。由控制台物化的项目提供完整回归入口。

```sh
python3 -B check_project.py
python3 -B demo.py
```

也可在项目目录的两个终端分别启动服务。按以下顺序启动，数据文件路径应互不相同。

```sh
python3 -B -m speech.service --db speech.sqlite3 --port 8821
python3 -B -m mix.service --db broadcast.sqlite3 --port 8822 --speech-port 8821
```

`demo.py` 在临时目录启动真实 HTTP 服务，跑五拍现场、封场并重开两个数据库回读场册。样例在 `samples/lecture.json`。相同的数据目录用于实际运行时，重启会保留请求、首执和场册。

## JSON HTTP 接口

操作人员请求发送到转播端。表中路由均接收 JSON 对象的 POST 请求。口述端的内部路由供转播端使用，两个事实查询接口只读。

| 路由 | 请求字段 | 返回 |
| --- | --- | --- |
| `/publish` | `program_id`, `first_beat`, `last_beat`, `source_id`, `limit`，可选 `default_preset`, `desks` | 固定稿和 `revision_id`。默认席为 `A`、`B`，省略 `default_preset` 时沿用源的默认值 |
| `/open` | `revision_id`, `request_id` | `show_id`、固定稿参数及 `initial_beat`，登记未齐时报待核 |
| `/examples/seed` | 可选 `example_ids` 数组，省略时补齐全部 | 样例与原固定稿、原场次的绑定。重复运行保留调档 |
| `/gain` | `show_id`, `request_id`, `beat`, `preset` | 生效拍与调档原执 |
| `/speech/actions` | `show_id`, `desk`, `request_id`, `beat`, `action` | `deliver` 的结局为 `sent` 或 `not_sent`，`end` 的结局为 `ended`，失答为 `pending` |
| `/advance` | `show_id`, `beat`，可选 `request_id` | `played` 时返回 `receipt_id`、`preset`、`gain` 及背景出处。待核时没有成功首执 |
| `/receipts` | `show_id`, `kind`, `request_id` | `kind` 为 `speech` 或 `background`，返回该类型原执或已知请求的待核状态 |
| `/seal` | `show_id`, `request_id` | `sealed` 及 `book_id`，或 `pending` 及所缺证据 |
| `/books/read` | `book_id` | 固定稿、收场原号和逐拍场册内容 |

`show_id`、`revision_id`、`book_id` 是整数。节目、席、源和业务请求号使用非空字符串。开场请求号和收场请求号分别全局绑定，口述、调档和推进请求号分别在同一场次及对应接口内绑定。省略推进原号时使用 `beat:<拍号>`。同拍的新推进原号会复领并指向该拍第一次成功的首执。同号同参复领或续办，异参返回 HTTP 409。拍和档位错误返回 400，未知归属、原号及错类型查询返回 404。待核用 HTTP 202 表示。

## 拍内规则

拍界包含首末拍。原设与限幅为 0 至 100 的整数档。未播拍采用不晚于该拍的最近生效调档，同一生效拍采用最后成功受理的一笔，复领原调档不会改变排序。已实播的拍保存其原设及增益快照，禁止从这一拍新受理调档。原设的来源是背景源的固定默认或指定原号的调档。

每席每拍最多接受一次实际送入。结束从指定拍起生效，已成立的送入保留在原拍。可以在当前拍以前先提交后续拍的口述和调档。正常推进核查口述端，未提交送入且取得该拍明确静音时，固定该席的静音。已核定静音的拍再到达送入时，原请求结为未实送。已经提交而尚无可得结局时保持待核。可以同号重投原送入或按原号查阅。

任一席确认实送时，背景增益取原设与限幅的较小值。两席静音时取原设。一席待核且另一席实送，或者原设已经低于或等于限幅时，背景可以先播。其他待核拍等候所缺结局。后来取得的口述证据用于核对出处，已经实播的背景始终按原号复领。

固定拍表内的背景和口述事实及相关原号齐备后才签发场册。每行含原设、限幅、实播档位、背景首执及两席出处。明确空拍的口述原号为空，结束确定的静音可按结束原号核对。已签发的场册可以按同号续查，回读始终使用签发时的快照。
