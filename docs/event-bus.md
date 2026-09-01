# QuantOS EventBus

M0-07 为 QuantOS 提供最小、确定、可测试的进程内事件通信和应用服务生命周期骨架。它们都是基础设施，不包含交易业务逻辑。

## Event 数据对象

统一、不可变的 Event 数据对象位于 `quantos/core/events.py`，包含 event_id、event_type、UTC timestamp、source 和明确类型的领域 payload。

EventBus 不修改 Event 或 payload。

## EventBus

运行机制位于 `quantos/events/`，提供：

- `subscribe(event_type, handler)`：按订阅顺序注册 async handler，同一 handler 不重复注册。
- `unsubscribe(event_type, handler)`：移除 handler；未找到时稳定返回 `False`。
- `publish(event)`：只顺序 await 对应 EventType 的 handler。
- `clear()`：只清空当前 EventBus 实例。
- `subscriber_count(event_type)`：返回指定类型的订阅数量。

当前执行模式：

- 单进程
- 仅内存
- asyncio
- handler 顺序执行，不并发 gather
- fail-fast：handler 失败后停止本次 publish，后续 handler 不执行

handler 异常会包装为 EventHandlerError，并通过异常链保留原始异常。日志只记录 event_type、handler 名称和异常类型，不记录 payload 或异常消息。

## ApplicationService 与 ServiceManager

ApplicationService 定义 async `start()` 和 `stop()` 生命周期接口。ServiceManager：

- 防止重复注册同一 service 实例
- 按注册顺序启动
- 按反向顺序停止
- 启动失败时停止后续启动，并反向停止已经启动的服务
- 关闭时即使某个 stop 失败，仍尝试停止其余服务，最后抛出汇总错误

FastAPI lifespan 会创建独立的 EventBus 和空 ServiceManager 并放入 `app.state`；关闭时停止服务、清空订阅，再释放 Redis 与 PostgreSQL 客户端资源。

## 当前没有

- Strategy、Risk 或 Execution 业务 service
- Event persistence
- retry
- dead-letter queue
- Redis Pub/Sub
- Redis Streams 或 Redis Queue
- Kafka、Celery 或分布式 EventBus
- 网络通信
- 公开 HTTP Event 发布接口
