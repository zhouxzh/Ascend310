"""Case-independent CLI for graph evidence and registered diagram adapters."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

SKILL_ROOT=Path(__file__).resolve().parents[1]
ADAPTER_ROOT=SKILL_ROOT/'adapters'


def read_adapter(name):
    if not re.fullmatch(r'[a-z][a-z0-9_-]*',name):
        raise ValueError('Invalid adapter identifier')
    directory=ADAPTER_ROOT/name
    data=json.loads((directory/'adapter.json').read_text(encoding='utf-8'))
    if data.get('schema_version')!=1 or data.get('id')!=name or not isinstance(data.get('models'),dict):
        raise ValueError(f'Invalid adapter declaration: {name}')
    for model,spec in data['models'].items():
        entry=spec.get('entrypoint','')
        script=(directory/entry).resolve()
        if not entry or not script.is_relative_to(directory.resolve()) or script.suffix!='.py' or not script.is_file():
            raise ValueError(f'Invalid entrypoint for {name}/{model}')
        if not isinstance(spec.get('arguments',[]),list) or any(not isinstance(v,str) for v in spec.get('arguments',[])):
            raise ValueError(f'Invalid arguments for {name}/{model}')
    return directory,data


def adapters():
    return [read_adapter(p.parent.name)[1] for p in sorted(ADAPTER_ROOT.glob('*/adapter.json'))]


def python_environment(directory):
    env=os.environ.copy()
    paths=[str(SKILL_ROOT/'scripts'),str(directory)]
    if env.get('PYTHONPATH'): paths.append(env['PYTHONPATH'])
    env['PYTHONPATH']=os.pathsep.join(paths)
    env['PYTHONDONTWRITEBYTECODE']='1'
    env['PYTHONIOENCODING']='utf-8'
    return env


def render_command(adapter,model,root):
    directory,data=read_adapter(adapter)
    if model not in data['models']:
        raise ValueError(f'Unknown model {model}; available: {", ".join(data["models"])}')
    spec=data['models'][model]
    return directory,[sys.executable,'-B',str(directory/spec['entrypoint']),
                      '--root',str(Path(root).resolve()),*spec.get('arguments',[])]


def main(argv=None):
    parser=argparse.ArgumentParser(description='模型结构证据与网络绘图适配器')
    commands=parser.add_subparsers(dest='action',required=True)
    commands.add_parser('list',help='列出已实现的案例和模型，不加载模型')
    extract=commands.add_parser('extract',help='从任意ONNX静态提取节点证据')
    extract.add_argument('--onnx',required=True,type=Path)
    extract.add_argument('--output',required=True,type=Path)
    render=commands.add_parser('render',help='只生成一个已注册模型')
    render.add_argument('--adapter',required=True)
    render.add_argument('--model',required=True)
    render.add_argument('--root',type=Path,default=Path.cwd())
    render.add_argument('--dry-run',action='store_true')
    test=commands.add_parser('test',help='运行通用内核或指定案例测试，不重画正式图片')
    test.add_argument('--adapter')
    args=parser.parse_args(argv)
    try:
        if args.action=='list':
            print(json.dumps(adapters(),ensure_ascii=False,indent=2))
            return 0
        if args.action=='extract':
            from onnx_graph import dump,extract
            dump(args.output,extract(args.onnx))
            print(str(args.output.resolve()))
            return 0
        if args.action=='render':
            directory,command=render_command(args.adapter,args.model,args.root)
            if args.dry_run:
                print(json.dumps(dict(adapter=args.adapter,model=args.model,command=command),ensure_ascii=False,indent=2))
                return 0
            return subprocess.run(command,cwd=args.root.resolve(),env=python_environment(directory)).returncode
        directory=read_adapter(args.adapter)[0] if args.adapter else SKILL_ROOT/'scripts'
        command=[sys.executable,'-B','-m','unittest','discover','-s',str(directory),'-p','test_*.py']
        return subprocess.run(command,env=python_environment(directory)).returncode
    except (ValueError,FileNotFoundError,json.JSONDecodeError) as error:
        parser.error(str(error))


if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    raise SystemExit(main())
