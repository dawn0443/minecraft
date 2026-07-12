import re
import os
import glob

def lrc_to_pr_xml(lrc_path, xml_path):
    try:
        content = ""
        for encoding in ['utf-8-sig', 'utf-8', 'gbk']:
            try:
                with open(lrc_path, 'r', encoding=encoding) as f:
                    content = f.read()
                break
            except: continue
        if not content: return False

        lines = re.split(r'\r?\n', content)
        pattern = re.compile(r'\[(\d+):(\d+)([\.:]\d+)\](.*)')
        parsed_lines = []
        
        for line in lines:
            match = pattern.match(line.strip())
            if match:
                min_, sec, ms_str, text = match.groups()
                ms = int(ms_str.replace('.','').replace(':','')) * (10 if len(ms_str.replace('.','').replace(':',''))==2 else 1)
                total_frames = int(((int(min_)*60 + int(sec)) * 1000 + ms) * 30 / 1000) # 轉換為 30 幀時間軸
                if text.strip():
                    parsed_lines.append((total_frames, text.strip()))
                    
        parsed_lines.sort(key=lambda x: x[0])
        if not parsed_lines: return False

        # XML 頭部信息
        xml_data = f'<?xml version="1.0" encoding="UTF-8"?>\n<xmeml version="4">\n<sequence id="sequence-1">\n<name>{os.path.basename(lrc_path)}</name>\n<duration>100000</duration>\n<rate><timebase>30</timebase><ntsc>FALSE</ntsc></rate>\n<tracks>\n<video>\n<track>\n'
        
        for i in range(len(parsed_lines)):
            start_f, text = parsed_lines[i]
            end_f = start_f + 75 # 默認顯示 2.5 秒 (75幀)
            if i < len(parsed_lines) - 1:
                if parsed_lines[i+1][0] - start_f < 75:
                    end_f = parsed_lines[i+1][0]
            
            xml_data += f'<generatoritem id="text-{i}">\n<name>{text}</name>\n<start>{start_f}</start>\n<end>{end_f}</end>\n<rate><timebase>30</timebase></rate>\n<effect>\n<name>Text</name>\n<effectid>Text</effectid>\n<parameter>\n<parameterid>text</parameterid>\n<name>Text</name>\n<value>{text}</value>\n</parameter>\n</effect>\n</generatoritem>\n'
            
        xml_data += '</track>\n</video>\n</tracks>\n</sequence>\n</xmeml>'
        
        with open(xml_path, 'w', encoding='utf-8') as f:
            f.write(xml_data)
        print(f"【XML生成成功】: {os.path.basename(xml_path)}")
        return True
    except Exception as e:
        print(f"出錯: {e}")
        return False

if __name__ == "__main__":
    for lrc in glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "*.lrc")):
        lrc_to_pr_xml(lrc, os.path.splitext(lrc)[0] + ".xml")
    os.system("pause")