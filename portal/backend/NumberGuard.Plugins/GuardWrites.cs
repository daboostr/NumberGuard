using System;
using Microsoft.Xrm.Sdk;

namespace NumberGuard.Plugins
{
    public sealed class GuardWrites : IPlugin
    {
        private readonly bool demoOnly;

        public GuardWrites(string unsecureConfig, string secureConfig)
        {
            if (!string.IsNullOrEmpty(unsecureConfig) &&
                !string.Equals(unsecureConfig, "allow-e164", StringComparison.Ordinal))
                throw new InvalidPluginExecutionException("Unknown NumberGuard plug-in configuration.");
            demoOnly = string.IsNullOrEmpty(unsecureConfig);
        }

        public void Execute(IServiceProvider provider)
        {
            var context = (IPluginExecutionContext)provider.GetService(typeof(IPluginExecutionContext));
            if (context.PrimaryEntityName != Policy.Table ||
                (context.MessageName != "Create" && context.MessageName != "Update"))
                return;
            if (!context.InputParameters.Contains("Target") ||
                !(context.InputParameters["Target"] is Entity))
                throw new InvalidPluginExecutionException("The NumberGuard registration target is missing.");
            var target = (Entity)context.InputParameters["Target"];
            if (target.LogicalName != Policy.Table)
                throw new InvalidPluginExecutionException("The NumberGuard registration target is invalid.");

            if (target.Contains(Policy.VoiceContact) || target.Contains(Policy.Status) || target.Contains(Policy.CheckedOn))
                throw new InvalidPluginExecutionException("Voice mapping and evidence are read-only.");

            if (context.MessageName == "Create")
            {
                var owner = target.GetAttributeValue<EntityReference>(Policy.Contact);
                if (owner == null || owner.LogicalName != "contact" || owner.Id == Guid.Empty)
                    throw new InvalidPluginExecutionException("A portal owner contact is required.");
                target[Policy.Phone] = Policy.CanonicalPhone(target.GetAttributeValue<string>(Policy.Phone), demoOnly);
                target[Policy.Status] = Policy.Unknown;
            }
            else
            {
                if (target.Contains(Policy.Contact))
                    throw new InvalidPluginExecutionException("The registration owner cannot be changed.");
                if (target.Contains(Policy.Phone))
                    target[Policy.Phone] = Policy.CanonicalPhone(target.GetAttributeValue<string>(Policy.Phone), demoOnly);
            }
        }
    }
}
