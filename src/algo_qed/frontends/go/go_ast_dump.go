package main

import (
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"strings"
)

type ParamJSON struct {
	Name string `json:"name"`
	Type string `json:"type"`
	Line int    `json:"line"`
}

type ContractJSON struct {
	Requires []string `json:"requires"`
	Ensures  []string `json:"ensures"`
	Modifies []string `json:"modifies"`
}

type FuncJSON struct {
	Name       string       `json:"name"`
	Line       int          `json:"line"`
	Params     []ParamJSON  `json:"params"`
	ReturnType string       `json:"return_type"`
	Contract   ContractJSON `json:"contract"`
	Body       []any        `json:"body"`
}

type ModuleJSON struct {
	File      string     `json:"file"`
	Package   string     `json:"package"`
	Functions []FuncJSON `json:"functions"`
}

func exprTypeStr(e ast.Expr) string {
	switch t := e.(type) {
	case *ast.Ident:
		return t.Name
	default:
		return "unknown"
	}
}

func parseContracts(doc *ast.CommentGroup) ContractJSON {
	c := ContractJSON{
		Requires: []string{},
		Ensures:  []string{},
		Modifies: []string{},
	}
	if doc == nil {
		return c
	}
	for _, comment := range doc.List {
		text := strings.TrimSpace(strings.TrimPrefix(comment.Text, "//"))
		text = strings.TrimSpace(strings.TrimPrefix(text, "/*"))
		text = strings.TrimSpace(strings.TrimSuffix(text, "*/"))
		if strings.HasPrefix(text, "@requires ") {
			c.Requires = append(c.Requires, strings.TrimSpace(strings.TrimPrefix(text, "@requires ")))
		} else if strings.HasPrefix(text, "@ensures ") {
			c.Ensures = append(c.Ensures, strings.TrimSpace(strings.TrimPrefix(text, "@ensures ")))
		} else if strings.HasPrefix(text, "@modifies ") {
			c.Modifies = append(c.Modifies, strings.TrimSpace(strings.TrimPrefix(text, "@modifies ")))
		}
	}
	return c
}

func dumpExpr(fset *token.FileSet, e ast.Expr) map[string]any {
	pos := fset.Position(e.Pos())
	switch x := e.(type) {
	case *ast.BasicLit:
		return map[string]any{"kind": "lit", "lit_kind": x.Kind.String(), "value": x.Value, "line": pos.Line}
	case *ast.Ident:
		if x.Name == "true" || x.Name == "false" {
			return map[string]any{"kind": "bool", "value": x.Name == "true", "line": pos.Line}
		}
		return map[string]any{"kind": "ident", "name": x.Name, "line": pos.Line}
	case *ast.UnaryExpr:
		return map[string]any{"kind": "unary", "op": x.Op.String(), "x": dumpExpr(fset, x.X), "line": pos.Line}
	case *ast.BinaryExpr:
		return map[string]any{
			"kind": "binary",
			"op":   x.Op.String(),
			"left": dumpExpr(fset, x.X),
			"right": dumpExpr(fset, x.Y),
			"line": pos.Line,
		}
	case *ast.ParenExpr:
		return dumpExpr(fset, x.X)
	case *ast.CallExpr:
		if id, ok := x.Fun.(*ast.Ident); ok {
			args := []any{}
			for _, a := range x.Args {
				args = append(args, dumpExpr(fset, a))
			}
			return map[string]any{"kind": "call", "name": id.Name, "args": args, "line": pos.Line}
		}
		return map[string]any{"kind": "unsupported", "construct": "call", "line": pos.Line}
	default:
		return map[string]any{"kind": "unsupported", "construct": fmt.Sprintf("%T", e), "line": pos.Line}
	}
}

func dumpStmt(fset *token.FileSet, s ast.Stmt) map[string]any {
	pos := fset.Position(s.Pos())
	switch x := s.(type) {
	case *ast.ReturnStmt:
		var val any = nil
		if len(x.Results) == 1 {
			val = dumpExpr(fset, x.Results[0])
		} else if len(x.Results) > 1 {
			return map[string]any{"kind": "unsupported", "construct": "multi_return", "line": pos.Line}
		}
		return map[string]any{"kind": "return", "value": val, "line": pos.Line}
	case *ast.AssignStmt:
		if len(x.Lhs) == 1 && len(x.Rhs) == 1 {
			if lhs, ok := x.Lhs[0].(*ast.Ident); ok {
				return map[string]any{
					"kind":   "assign",
					"tok":    x.Tok.String(),
					"target": lhs.Name,
					"value":  dumpExpr(fset, x.Rhs[0]),
					"line":   pos.Line,
				}
			}
		}
		return map[string]any{"kind": "unsupported", "construct": "assign", "line": pos.Line}
	case *ast.IfStmt:
		if x.Init != nil {
			return map[string]any{"kind": "unsupported", "construct": "if_init", "line": pos.Line}
		}
		thenBody := []any{}
		for _, st := range x.Body.List {
			thenBody = append(thenBody, dumpStmt(fset, st))
		}
		elseBody := []any{}
		if x.Else != nil {
			if blk, ok := x.Else.(*ast.BlockStmt); ok {
				for _, st := range blk.List {
					elseBody = append(elseBody, dumpStmt(fset, st))
				}
			} else {
				elseBody = append(elseBody, dumpStmt(fset, x.Else))
			}
		}
		return map[string]any{
			"kind": "if",
			"cond": dumpExpr(fset, x.Cond),
			"then": thenBody,
			"else": elseBody,
			"line": pos.Line,
		}
	case *ast.EmptyStmt:
		return map[string]any{"kind": "pass", "line": pos.Line}
	default:
		return map[string]any{"kind": "unsupported", "construct": fmt.Sprintf("%T", s), "line": pos.Line}
	}
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: go_ast_dump <file.go>")
		os.Exit(2)
	}
	filePath := os.Args[1]
	fset := token.NewFileSet()
	node, err := parser.ParseFile(fset, filePath, nil, parser.ParseComments)
	if err != nil {
		fmt.Fprintf(os.Stderr, "parse error: %v\n", err)
		os.Exit(1)
	}

	mod := ModuleJSON{
		File:      filePath,
		Package:   node.Name.Name,
		Functions: []FuncJSON{},
	}

	for _, decl := range node.Decls {
		fn, ok := decl.(*ast.FuncDecl)
		if !ok || fn.Body == nil {
			continue
		}
		pos := fset.Position(fn.Pos())
		params := []ParamJSON{}
		if fn.Type.Params != nil {
			for _, field := range fn.Type.Params.List {
				tstr := exprTypeStr(field.Type)
				ppos := fset.Position(field.Pos())
				for _, name := range field.Names {
					params = append(params, ParamJSON{Name: name.Name, Type: tstr, Line: ppos.Line})
				}
			}
		}
		retType := "None"
		if fn.Type.Results != nil && len(fn.Type.Results.List) == 1 {
			retType = exprTypeStr(fn.Type.Results.List[0].Type)
		}
		body := []any{}
		for _, st := range fn.Body.List {
			body = append(body, dumpStmt(fset, st))
		}
		mod.Functions = append(mod.Functions, FuncJSON{
			Name:       fn.Name.Name,
			Line:       pos.Line,
			Params:     params,
			ReturnType: retType,
			Contract:   parseContracts(fn.Doc),
			Body:       body,
		})
	}

	enc := json.NewEncoder(os.Stdout)
	if err := enc.Encode(mod); err != nil {
		fmt.Fprintf(os.Stderr, "encode error: %v\n", err)
		os.Exit(1)
	}
}
