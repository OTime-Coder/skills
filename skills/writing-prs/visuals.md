# 选择最小视图

按 [主流程](SKILL.md) 中的审阅问题选一种表达，紧贴它支持的结论。一段输入输出已经能说明问题时，可以省去结构图。下面是虚构的写作示例，使用时换成目标版本的事实。

## 契约与行为

以下示例都围绕同一个配置读取器。根据审阅者要判断的事项取用。

**核对公开签名**。保留变化附近的类型上下文。

```diff
 interface Config {
     readonly name: string;
+    readonly enabled: boolean | undefined;
 }
```

**核对解析结果**。并排展示容易混淆的输入。这里假设 `readConfig` 接收 JSON 文本。

```ts
readConfig('{"name":"sync"}').enabled                // undefined
readConfig('{"name":"sync","enabled":false}').enabled // false
```

**核对已有行为**。对同一入口和同一输入比较结果。新增的失败条件值得单列。

| 输入片段 | 变更前 | 变更后 |
| --- | --- | --- |
| 省略 `enabled` | 返回的对象没有该属性 | 该属性值为 `undefined` |
| `"enabled": false` | 忽略该字段 | 保留 `false` |
| `"enabled": 0` | 忽略该字段 | 读取配置时抛出 `INVALID_CONFIG` |

**核对待决方案**。只列实际可行、代价不同的方案。已确定的设计可用一句话交代理由。

| 方案 | 收益 | 代价 |
| --- | --- | --- |
| 读取时填入默认值 | 调用者总能得到布尔值 | 无法区分省略和显式开启 |
| 原样保留省略状态 | 支持检查配置中是否写了该字段 | 查询生效值时需要应用默认值 |

如果调用者要审计配置文件，建议选第二种，保留原始声明。

## 结构与执行顺序

| 审阅问题 | 视图 | 保留的信息 |
| --- | --- | --- |
| 哪条逻辑分支改变了结果 | 伪代码 diff | 触发条件、返回值、副作用 |
| 新增调用发生在写入之前还是之后 | 调用树 diff | 入口、顺序与失败位置 |
| 谁持有界面状态 | 组件树 | 状态所有者、受影响的子组件 |
| 重构后职责移到了哪里 | 浅层目录树 | 模块边界及变化的依赖 |
| 跨服务请求如何完成 | Mermaid 时序图 | 参与方、关键消息与等待点 |

例如，权限检查需要在写入之前完成。调用树只保留能核对这一顺序的调用。

```diff
 submitRequest
   validateInput
+  checkPermission
   persistRequest
   recordAudit
```

视图选型参考 Dex Horthy 的 [show-me](https://github.com/humanlayer/skills/blob/main/plugins/show-me/skills/show-me/SKILL.md) 和 Matt Pocock 的 [pr](https://github.com/mattpocock/skills/blob/main/skills/engineering/pr/SKILL.md)。
