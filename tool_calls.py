"""Tools for a writer: in the format its own chat template was trained on where that is known, as one JSON object otherwise."""
import json
import re


def tool(name, description, properties):
    return {"type": "function", "function": {"name": name, "description": description,
                                             "parameters": {"type": "object", "properties": properties, "required": list(properties)}}}


def native(chat_template):
    """Whether the template takes tools and the model answers with <function=name><parameter=key> blocks."""
    return "<function=" in (chat_template or "")


def plain(messages, tools):
    """The same conversation for a writer without native tools: the tools described in the system text, calls and results as text."""
    described = "\n".join(json.dumps(entry["function"], ensure_ascii=False) for entry in tools)
    system = (messages[0]["content"] + "\n\n# Tools\n" + described
              + '\n\nEach of your turns is one tool call and nothing else, as one JSON object: {"tool": "its name", "arguments": {...}}')
    said = [{"role": "system", "content": system}]
    for message in messages[1:]:
        if message.get("tool_calls"):
            call = message["tool_calls"][0]["function"]
            said.append({"role": "assistant", "content": json.dumps({"tool": call["name"], "arguments": call["arguments"]}, ensure_ascii=False)})
        else:
            said.append({"role": "user" if message["role"] == "tool" else message["role"],
                         "content": ("# Result\n" if message["role"] == "tool" else "") + message["content"]})
    return said


def parse(reply, tools):
    """(tool name, its arguments, what is wrong with the call) of a reply; no name when it calls nothing."""
    offered = {entry["function"]["name"]: entry["function"]["parameters"]["properties"] for entry in tools}
    called = re.search(r"<function=([\w-]+)>(.*)", reply, re.S)
    if called:
        name = called.group(1)
        given = dict(re.findall(r"<parameter=([\w-]+)>\n?(.*?)\n?(?:</parameter>|(?=<parameter=)|(?=</function>)|\Z)", called.group(2), re.S))
    else:
        start = reply.find("{")
        try:
            found = json.JSONDecoder(strict=False).raw_decode(reply[start:])[0] if start >= 0 else {}
        except ValueError:
            found = {}
        name, given = str(found.get("tool") or ""), found.get("arguments") or {}
        if not name:
            return "", {}, ""
    if name not in offered or not isinstance(given, dict):
        return name, {}, f"There is no tool {name}. The tools are: {', '.join(offered)}."
    arguments = {}
    for key, part in offered[name].items():
        value = given.get(key)
        if isinstance(value, str) and part["type"] != "string":
            try:
                value = json.loads(value, strict=False)
            except ValueError as error:
                return name, {}, f"{key} is not valid JSON: {error}."
        if value is None or part["type"] == "array" and not isinstance(value, list):
            return name, {}, f"{key} is missing." if value is None else f"{key} is not a list."
        arguments[key] = value
    return name, arguments, ""
