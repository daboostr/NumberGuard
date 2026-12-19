using System;
using System.Linq;
using Microsoft.Xrm.Sdk;

namespace NumberGuard.Plugins
{
    public static class Policy
    {
        public const string Table = "ng_registeredphone";
        public const string Phone = "ng_phonenumber";
        public const string Contact = "ng_contact";
        public const string VoiceContact = "ng_voicecontact";
        public const string Status = "ng_enrollmentstatus";
        public const string CheckedOn = "ng_evidencecheckedon";
        public const string Unknown = "Unknown";

        public static string CanonicalPhone(string value, bool demoOnly)
        {
            if (string.IsNullOrWhiteSpace(value)) throw new InvalidPluginExecutionException("A phone number is required.");
            var input = value.Trim();
            if (input.Any(c => !(c >= '0' && c <= '9') && c != '+' && c != ' ' && c != '-' && c != '(' && c != ')'))
                throw new InvalidPluginExecutionException("Enter a phone number without extensions or unsupported characters.");
            if (input.Count(c => c == '+') > 1 || (input.Contains("+") && input[0] != '+'))
                throw new InvalidPluginExecutionException("Invalid phone number.");
            var digits = new string(input.Where(c => c >= '0' && c <= '9').ToArray());
            if (!input.StartsWith("+") && digits.Length == 10) digits = "1" + digits;
            if (digits.Length < 8 || digits.Length > 15 || digits[0] == '0' ||
                (!input.StartsWith("+") && (digits.Length != 11 || digits[0] != '1')))
                throw new InvalidPluginExecutionException("Use an E.164 number or a 10-digit NANP number.");
            var result = "+" + digits;
            if (demoOnly && !(result.Length == 12 && result.StartsWith("+120255501", StringComparison.Ordinal)))
                throw new InvalidPluginExecutionException("This demo accepts only the reserved +1 202 555 0100-0199 range.");
            return result;
        }

    }
}
