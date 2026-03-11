import os

def fix_imports():
    directory = r"c:\Users\SSLTP11340\Desktop\p-card-policy-agent"
    count = 0
    for root, dirs, files in os.walk(directory):
        if 'venv' in root or '.venv' in root or '.git' in root or '__pycache__' in root:
            continue
        for file in files:
            if file.endswith('.py'):
                path = os.path.join(root, file)
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        content = f.read()
                    
                    if 'from ' in content:
                        content = content.replace('from ', 'from ')
                        with open(path, 'w', encoding='utf-8') as f:
                            f.write(content)
                        count += 1
                        print(f"Fixed {path}")
                except Exception as e:
                    print(f"Error processing {path}: {e}")
    print(f"Total files fixed: {count}")

if __name__ == "__main__":
    fix_imports()
