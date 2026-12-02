"""双拍静音基准（quiet pair）保护规则。

本包实现 QUIET_PAIR.md 约定的相邻两拍参考档保护：

* ``config`` 负责开场参数解析、绑定与持久化；
* ``engine`` 负责在给定已提交事实与在途口述证据时，裁决一笔请求
  （调档或首次实送）属于 ``allow`` / ``pending`` / ``reject``；
* ``gain_flow`` 与 ``speech_flow`` 把裁决接入既有 HTTP 办理链路；
* ``bookref`` 负责封册时选取 ``quiet_reference``。
"""
