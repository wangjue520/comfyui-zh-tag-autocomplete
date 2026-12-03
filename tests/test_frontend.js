const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.resolve(__dirname, "..");
let extension;
const requests = [];
let onlineAvailable = true;
const rows = JSON.parse(fs.readFileSync(path.join(root, "data", "tags.json"), "utf8"));
const statusElements = [];

const context = vm.createContext({
    console,
    setTimeout,
    clearTimeout,
    Event: class Event {
        constructor(type) { this.type = type; }
    },
    window: {},
    document: {
        body: { appendChild: (el) => statusElements.push(el) },
        createElement: () => ({ style: {}, setAttribute: () => {} }),
    },
    app: {
        extensions: [],
        extensionManager: { setting: { get: () => undefined } },
        ui: { settings: { getSettingValue: () => undefined } },
        registerExtension: (value) => { extension = value; },
    },
    fetch: async (url) => {
        if (url === "/zh_tag_autocomplete/tags.json") return { json: async () => rows };
        if (url.startsWith("/zh_tag_autocomplete/translate?q=")) {
            const query = decodeURIComponent(url.split("?q=")[1]);
            requests.push(query);
            if (!onlineAvailable) return { ok: false };
            const text = query === "一个词典里没有的描述" ? "a translated phrase" : "";
            return { ok: true, json: async () => ({ text }) };
        }
        throw new Error(`Unexpected fetch: ${url}`);
    },
});

const source = fs.readFileSync(path.join(root, "web", "zh_tag_autocomplete.js"), "utf8")
    .replace('import { app } from "../../scripts/app.js";', "")
    .replaceAll("import.meta.url", '"http://localhost/"')
    .replace("window.zhTagAutocomplete = {", "window.zhTagAutocomplete = { choose, state, translationQuery, record, locate, undoLast, kept,");
vm.runInContext(source, context, { filename: "zh_tag_autocomplete.js" });

async function run() {
    const api = context.window.zhTagAutocomplete;
    await api.loadData();

    const autoTranslate = extension.settings.find((setting) => setting.id === "ZhTag.AutoTranslateV2");
    assert.equal(autoTranslate.defaultValue, true, "实时翻译应默认开启");
    assert.equal(api.translationQuery("一个词典里没有的描述1girl"), "一个词典里没有的描述", "补全翻译不能发送尾部英文");

    let out = await api.translateString("一个词典里没有的描述1girl");
    assert.equal(out, "a translated phrase 1girl", "翻译中文时不能吞掉连写的英文 tag");
    assert.deepEqual(requests, ["一个词典里没有的描述"], "只能把中文部分发送给翻译接口");

    out = await api.translateString("(黑丝1girl:1.2)");
    assert.equal(out, "(black thighhighs 1girl:1.2)", "本地词典翻译也必须保留英文和权重");

    onlineAvailable = false;
    out = await api.translateString("1girl另一个词典里没有的描述");
    assert.equal(out, "1girl另一个词典里没有的描述", "离线时混合原文应保持不变");
    assert.equal(requests.at(-1), "另一个词典里没有的描述", "离线请求同样不能包含英文 tag");
    const offlineRequestCount = requests.length;
    out = await api.translateString("离线后继续使用本地词典");
    assert.equal(out, "离线后继续使用本地词典", "未收录中文在离线时应保留");
    assert.equal(requests.length, offlineRequestCount, "熔断期间不应继续发送在线请求");
    assert.equal(statusElements[0].textContent, "无网络连接，已切换本地翻译，不影响出图");
    assert.equal(statusElements[0].style.display, "block", "断网状态应显示在界面上");

    function chooseAt(value, tokenEnd) {
        const textarea = {
            value,
            selectionStart: tokenEnd,
            selectionEnd: tokenEnd,
            dispatchEvent: () => {},
            focus: () => {},
        };
        Object.assign(api.state, {
            textarea,
            results: [{ e: { tag: "black_thighhighs" } }],
            tokenStart: 0,
            tokenEnd,
        });
        api.choose(0);
        return textarea.value;
    }

    assert.equal(chooseAt("黑丝1girl", 7), "black thighhighs 1girl", "候选插入不能吞掉尾部英文");
    assert.equal(chooseAt("黑丝1girl", 2), "black thighhighs 1girl", "光标在英文前时也不能吞掉英文");

    // 撤回：只认完整的片段，多处时取离原位置最近的
    assert.equal(api.locate("long hair, hair, ", "hair, ", 11), 11, "不能误伤 long hair 里的 hair");
    assert.equal(api.locate("a, smile, b, smile, ", "smile, ", 13), 13, "有多处时取最近的");
    assert.equal(api.locate("long hair", "hair", 5), -1, "不是完整片段就不算");
    function undoBox(value) {
        return { value, selectionStart: value.length, selectionEnd: value.length, scrollTop: 0, dispatchEvent: () => {}, closest: () => null, tagName: "TEXTAREA" };
    }
    const box = undoBox("1girl, black thighhighs, smile");
    api.record(box, 7, "黑丝，", "black thighhighs, ", true);
    api.record(box, 25, "微笑", "grin", true); // 这段之后被手改成了别的，撤回时应跳过
    assert.ok(api.undoLast(box), "应能撤回更早的一次");
    assert.equal(box.value, "1girl, 黑丝，smile", "撤回后恢复中文，之后打的字保留");
    assert.equal(api.undoLast(box), null, "撤完了就没有了");
    const box2 = undoBox("(twintails:1.2), x");
    api.record(box2, 1, "双马尾", "twintails", true);
    api.undoLast(box2);
    assert.equal(box2.value, "(双马尾:1.2), x", "权重括号里的也能撤回");
    assert.ok(api.kept.get(box).has("黑丝"), "撤回过的片段不再自动翻译");

    console.log("Frontend tests passed");
}

run().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});
