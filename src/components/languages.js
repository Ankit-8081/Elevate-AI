// Kept apart from the editor, so pages can use it without loading CodeMirror
export const LANGUAGES = {
  python: { name: "Python", template: 'print("Hello")\n' },
  javascript: { name: "JavaScript", template: 'console.log("Hello");\n' },
  typescript: { name: "TypeScript", template: 'const message: string = "Hello";\nconsole.log(message);\n' },
  c: { name: "C", template: '#include <stdio.h>\n\nint main(void) {\n    printf("Hello\\n");\n    return 0;\n}\n' },
  cpp: { name: "C++", template: '#include <iostream>\nusing namespace std;\n\nint main() {\n    cout << "Hello" << endl;\n    return 0;\n}\n' },
  java: { name: "Java", template: 'public class Main {\n    public static void main(String[] args) {\n        System.out.println("Hello");\n    }\n}\n' },
  csharp: { name: "C#", template: 'using System;\n\nclass Program {\n    static void Main() {\n        Console.WriteLine("Hello");\n    }\n}\n' },
  go: { name: "Go", template: 'package main\n\nimport "fmt"\n\nfunc main() {\n    fmt.Println("Hello")\n}\n' },
  rust: { name: "Rust", template: 'fn main() {\n    println!("Hello");\n}\n' },
  kotlin: { name: "Kotlin", template: 'fun main() {\n    println("Hello")\n}\n' },
  swift: { name: "Swift", template: 'print("Hello")\n' },
  php: { name: "PHP", template: '<?php\necho "Hello\\n";\n' },
  ruby: { name: "Ruby", template: 'puts "Hello"\n' },
  sql: { name: "SQL (SQLite)", template: "SELECT 'Hello';\n" },
};

export const NEW_CODE = { language: "python", drafts: {}, lastRun: null };
export const codeOf = ({ language, drafts }) => drafts[language] ?? LANGUAGES[language].template;
